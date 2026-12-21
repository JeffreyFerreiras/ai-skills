use std::{
    ffi::OsStr,
    io::{self, PipeReader, PipeWriter},
    mem::{size_of, zeroed},
    os::windows::{
        ffi::OsStrExt,
        io::{AsRawHandle, FromRawHandle, OwnedHandle},
    },
    path::Path,
    ptr::{null, null_mut},
    time::{Duration, Instant},
};
use windows_sys::Win32::{
    Foundation::*,
    System::{JobObjects::*, Threading::*},
};

fn check(ok: i32) -> io::Result<()> {
    if ok == 0 {
        Err(io::Error::last_os_error())
    } else {
        Ok(())
    }
}
fn wide(s: &OsStr) -> Vec<u16> {
    s.encode_wide().chain([0]).collect()
}

fn quote(arg: &str) -> String {
    let mut s = String::from("\"");
    let mut slashes = 0;
    for ch in arg.chars() {
        if ch == '\\' {
            slashes += 1;
            continue;
        }
        s.push_str(&"\\".repeat(if ch == '"' { slashes * 2 + 1 } else { slashes }));
        s.push(ch);
        slashes = 0;
    }
    s.push_str(&"\\".repeat(slashes * 2));
    s.push('"');
    s
}
struct Attributes(Vec<usize>);
impl Drop for Attributes {
    fn drop(&mut self) {
        unsafe { DeleteProcThreadAttributeList(self.0.as_mut_ptr().cast()) }
    }
}

pub struct Tree {
    process: OwnedHandle,
    thread: OwnedHandle,
    job: OwnedHandle,
}
pub struct Pipes {
    pub input: PipeWriter,
    pub out: PipeReader,
    pub err: PipeReader,
}
impl Tree {
    pub fn pid(&self) -> u32 {
        unsafe { GetProcessId(self.process.as_raw_handle()) }
    }
    pub fn create(
        exe: &Path,
        args: &[String],
        env: &[(String, String)],
    ) -> io::Result<(Self, Pipes)> {
        let (input, write) = io::pipe()?;
        let (read, out) = io::pipe()?;
        let (errors, err) = io::pipe()?;
        let handles = [
            input.as_raw_handle(),
            out.as_raw_handle(),
            err.as_raw_handle(),
        ];
        let file = wide(exe.as_os_str());
        let mut cmd = wide(OsStr::new(
            &std::iter::once(exe.to_string_lossy().to_string())
                .chain(args.iter().cloned())
                .map(|s| quote(&s))
                .collect::<Vec<_>>()
                .join(" "),
        ));
        if cmd.len() > 32767 || cmd[..cmd.len() - 1].contains(&0) {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid command length or NUL",
            ));
        }
        let first = args.first().map(String::as_str);
        let route = args
            .windows(2)
            .find(|pair| pair[0] == "--model")
            .map_or("", |pair| pair[1].as_str());
        let mut vars = std::env::vars_os()
            .filter(|(key, _)| {
                let name = key.to_string_lossy().to_ascii_uppercase();
                let allowed = match name.as_str() {
                    "SYSTEMROOT" | "WINDIR" | "SYSTEMDRIVE" | "TEMP" | "TMP" | "USERPROFILE"
                    | "HOME" | "LOCALAPPDATA" | "APPDATA" | "PROGRAMDATA" | "PROGRAMFILES"
                    | "PROGRAMFILES(X86)" | "USERNAME" | "USERDOMAIN" | "HOMEDRIVE"
                    | "HOMEPATH" | "LANG" | "TZ" | "XDG_CONFIG_HOME" | "XDG_STATE_HOME"
                    | "XDG_DATA_HOME" | "XDG_CACHE_HOME" => true,
                    "CODEX_HOME" => matches!(first, Some("queue" | "--no-daemon")),
                    "OPENCODE_GO_API_KEY" => {
                        first == Some("serve")
                            || (first == Some("run") && route.starts_with("opencode-go/"))
                    }
                    "OPENCODE_API_KEY" => first == Some("run") && route.starts_with("opencode/"),
                    "PROBE_OPENCODE_EXE" | "PROBE_DELAY_SECONDS" => {
                        first == Some("run")
                            && exe
                                .file_name()
                                .is_some_and(|s| s.eq_ignore_ascii_case("delayed_opencode.exe"))
                    }
                    "ANTHROPIC_API_KEY" | "CLAUDE_CODE_OAUTH_TOKEN" | "CLAUDE_CONFIG_DIR" => {
                        first == Some("--print") && args.iter().any(|s| s == "--safe-mode")
                    }
                    "CURSOR_API_KEY" => args.iter().any(|s| s == "--mode=ask"),
                    _ => false,
                };
                allowed && !env.iter().any(|(k, _)| k.eq_ignore_ascii_case(&name))
            })
            .collect::<Vec<_>>();
        vars.extend(env.iter().map(|(k, v)| (k.into(), v.into())));
        let system = std::path::PathBuf::from(
            std::env::var_os("SystemRoot")
                .ok_or_else(|| io::Error::other("missing Windows system directory"))?,
        );
        vars.push(("PATH".into(), system.join("System32").into_os_string()));
        vars.sort_by_key(|(k, _)| k.to_string_lossy().to_ascii_uppercase());
        let mut block = Vec::new();
        for (k, v) in vars {
            block.extend(k.encode_wide());
            block.push(61);
            block.extend(wide(&v));
        }
        block.push(0);
        unsafe {
            let raw = CreateJobObjectW(null(), null());
            if raw.is_null() {
                return Err(io::Error::last_os_error());
            }
            let job = OwnedHandle::from_raw_handle(raw);
            let mut limits: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = zeroed();
            limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            check(SetInformationJobObject(
                raw,
                JobObjectExtendedLimitInformation,
                (&raw const limits).cast(),
                size_of_val(&limits) as _,
            ))?;
            for h in handles {
                check(SetHandleInformation(
                    h,
                    HANDLE_FLAG_INHERIT,
                    HANDLE_FLAG_INHERIT,
                ))?;
            }
            let mut bytes = 0;
            InitializeProcThreadAttributeList(null_mut(), 2, 0, &mut bytes);
            let mut mem = vec![0usize; bytes.div_ceil(size_of::<usize>())];
            let list = mem.as_mut_ptr().cast();
            check(InitializeProcThreadAttributeList(list, 2, 0, &mut bytes))?;
            let _attributes = Attributes(mem);
            for (key, pointer, size) in [
                (
                    PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                    handles.as_ptr().cast(),
                    size_of_val(&handles),
                ),
                (
                    PROC_THREAD_ATTRIBUTE_JOB_LIST,
                    (&raw const raw).cast(),
                    size_of::<HANDLE>(),
                ),
            ] {
                check(UpdateProcThreadAttribute(
                    list,
                    0,
                    key as _,
                    pointer,
                    size,
                    null_mut(),
                    null(),
                ))?;
            }
            let mut si: STARTUPINFOEXW = zeroed();
            si.StartupInfo.cb = size_of_val(&si) as _;
            si.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
            [
                si.StartupInfo.hStdInput,
                si.StartupInfo.hStdOutput,
                si.StartupInfo.hStdError,
            ] = handles;
            si.lpAttributeList = list;
            let mut pi: PROCESS_INFORMATION = zeroed();
            check(CreateProcessW(
                file.as_ptr(),
                cmd.as_mut_ptr(),
                null(),
                null(),
                1,
                EXTENDED_STARTUPINFO_PRESENT
                    | CREATE_SUSPENDED
                    | CREATE_NO_WINDOW
                    | CREATE_UNICODE_ENVIRONMENT,
                block.as_ptr().cast(),
                null(),
                &si.StartupInfo,
                &mut pi,
            ))?;
            Ok((
                Tree {
                    process: OwnedHandle::from_raw_handle(pi.hProcess),
                    thread: OwnedHandle::from_raw_handle(pi.hThread),
                    job,
                },
                Pipes {
                    input: write,
                    out: read,
                    err: errors,
                },
            ))
        }
    }
    pub fn resume(&self) -> io::Result<()> {
        if unsafe { ResumeThread(self.thread.as_raw_handle()) } == u32::MAX {
            return Err(io::Error::last_os_error());
        }
        Ok(())
    }
    pub fn exit(&self) -> io::Result<Option<u32>> {
        unsafe {
            match WaitForSingleObject(self.process.as_raw_handle(), 0) {
                WAIT_TIMEOUT => Ok(None),
                WAIT_OBJECT_0 => {
                    let mut code = 0;
                    check(GetExitCodeProcess(self.process.as_raw_handle(), &mut code))?;
                    Ok(Some(code))
                }
                _ => Err(io::Error::last_os_error()),
            }
        }
    }
    pub fn settle(&self) -> io::Result<()> {
        let start = Instant::now();
        unsafe {
            let job = self.job.as_raw_handle();
            check(TerminateJobObject(job, 1))?;
            loop {
                let mut stats: JOBOBJECT_BASIC_ACCOUNTING_INFORMATION = zeroed();
                check(QueryInformationJobObject(
                    job,
                    JobObjectBasicAccountingInformation,
                    (&raw mut stats).cast(),
                    size_of_val(&stats) as _,
                    null_mut(),
                ))?;
                if stats.ActiveProcesses == 0 {
                    return Ok(());
                }
                if start.elapsed() > Duration::from_secs(2) {
                    return Err(io::ErrorKind::TimedOut.into());
                }
                std::thread::sleep(Duration::from_millis(5));
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quote_wraps_plain_and_empty_arguments() {
        assert_eq!(quote(""), "\"\"");
        assert_eq!(quote("plain"), "\"plain\"");
        assert_eq!(quote("a b"), "\"a b\"");
    }

    #[test]
    fn quote_escapes_embedded_quotes_and_trailing_backslashes() {
        assert_eq!(quote("a\"b"), "\"a\\\"b\"");
        assert_eq!(quote("a\\"), "\"a\\\\\"");
        assert_eq!(quote("a\\\\"), "\"a\\\\\\\\\"");
        assert_eq!(quote("a\\\"b"), "\"a\\\\\\\"b\"");
    }

    #[test]
    fn quote_preserves_backslashes_before_other_characters() {
        assert_eq!(quote("a\\b"), "\"a\\b\"");
        assert_eq!(quote("C:\\work\\tool.exe"), "\"C:\\work\\tool.exe\"");
    }

    #[test]
    fn wide_is_nul_terminated() {
        assert_eq!(wide(OsStr::new("ab")), vec![97, 98, 0]);
        assert_eq!(wide(OsStr::new("")), vec![0]);
    }
}
