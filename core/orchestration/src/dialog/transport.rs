//! One private OpenCode 2.4.5 process per dialog. No URL resolution, proxies,
//! redirects, connection reuse or automatic retries (especially for prompts).
use crate::{
    Result,
    contract::sha256,
    process::{Pipes, Tree},
};
use serde_json::Value;
use std::{
    io::{self, BufRead, BufReader, PipeWriter, Read, Write},
    net::{Ipv4Addr, SocketAddr, TcpStream},
    path::Path,
    sync::{Arc, OnceLock, mpsc},
    thread,
    time::{Duration, Instant},
};
use windows_sys::Win32::Security::Cryptography::{
    BCRYPT_USE_SYSTEM_PREFERRED_RNG, BCryptGenRandom, CRYPT_STRING_BASE64, CRYPT_STRING_NOCRLF,
    CryptBinaryToStringA,
};

const LIMIT: usize = 4 * 1024 * 1024;
const LOCAL: &str = "http://127.0.0.1:";

fn credentials() -> Result<(String, String)> {
    let mut random = [0; 32];
    // SAFETY: the system RNG fills exactly the supplied buffer.
    if unsafe {
        BCryptGenRandom(
            std::ptr::null_mut(),
            random.as_mut_ptr(),
            random.len() as u32,
            BCRYPT_USE_SYSTEM_PREFERRED_RNG,
        )
    } != 0
    {
        return Err("server credential generation failed".into());
    }
    let password = sha256(&random);
    let pair = format!("opencode:{password}");
    let mut encoded = [0; 128];
    let mut length = encoded.len() as u32;
    // SAFETY: both byte spans are valid for their stated lengths. On success
    // the returned length excludes the terminating NUL.
    if unsafe {
        CryptBinaryToStringA(
            pair.as_ptr(),
            pair.len() as u32,
            CRYPT_STRING_BASE64 | CRYPT_STRING_NOCRLF,
            encoded.as_mut_ptr(),
            &mut length,
        )
    } == 0
    {
        return Err("server credential encoding failed".into());
    }
    let header = std::str::from_utf8(&encoded[..length as usize])?;
    Ok((password, format!("Authorization: Basic {header}\r\n")))
}

fn remaining(deadline: Instant) -> Result<Duration> {
    deadline
        .checked_duration_since(Instant::now())
        .filter(|d| !d.is_zero())
        .ok_or_else(|| "OpenCode server timed out".into())
}

fn endpoint(line: &[u8]) -> Result<SocketAddr> {
    let data: Value = serde_json::from_slice(line).map_err(|_| "invalid server announcement")?;
    let url = data["url"].as_str().ok_or("missing server URL")?;
    let port = url
        .strip_prefix(LOCAL)
        .and_then(|p| p.parse::<u16>().ok())
        .filter(|p| *p != 0 && url == format!("{LOCAL}{p}"))
        .ok_or("invalid local server URL")?;
    Ok((Ipv4Addr::LOCALHOST, port).into())
}

pub struct Server {
    child: Arc<Tree>,
    // --stdio ties the server's lifetime to this pipe.
    input: Option<PipeWriter>,
    addr: SocketAddr,
    authorization: String,
    deadline: Instant,
}

impl Server {
    pub fn start(
        exe: &Path,
        deadline: Instant,
        child: Arc<OnceLock<Arc<Tree>>>,
        isolation: &[(String, String)],
    ) -> Result<Self> {
        let due = deadline.min(Instant::now() + Duration::from_secs(10));
        remaining(due)?;
        let (password, authorization) = credentials()?;
        let args = ["serve", "--stdio", "--hostname", "127.0.0.1", "--port", "0"].map(String::from);
        let mut env = isolation.to_vec();
        env.extend([
            ("OPENCODE_SERVER_USERNAME".into(), "opencode".into()),
            ("OPENCODE_SERVER_PASSWORD".into(), password),
            (
                "OPENCODE_CONFIG_CONTENT".into(),
                // An isolated OpenCode DB has no saved provider accounts.
                // Let OpenCode resolve the inherited Go key in memory.
                r#"{"permission":{"*":"deny"},"provider":{"opencode-go":{"options":{"apiKey":"{env:OPENCODE_GO_API_KEY}"}}}}"#.into(),
            ),
        ]);
        let (tree, Pipes { input, out, err }) = Tree::create(exe, &args, &env)?;
        let mut server = Self {
            child: Arc::new(tree),
            input: Some(input),
            addr: (Ipv4Addr::LOCALHOST, 0).into(),
            authorization,
            deadline: due,
        };
        child
            .set(server.child.clone())
            .map_err(|_| "OpenCode server already started")?;
        // Never buffer or echo worker diagnostics. The startup line alone is
        // interpreted, and the control thread need never block reading it.
        let (tx, rx) = mpsc::channel();
        thread::Builder::new().spawn(move || {
            let mut reader = BufReader::new(out);
            let mut line = Vec::new();
            if reader
                .by_ref()
                .take(1024)
                .read_until(b'\n', &mut line)
                .is_ok()
                && line.ends_with(b"\n")
            {
                let _ = tx.send(line);
                let _ = io::copy(&mut reader.take(LIMIT as u64), &mut io::sink());
            }
        })?;
        thread::Builder::new().spawn(move || {
            let _ = io::copy(&mut err.take(LIMIT as u64), &mut io::sink());
        })?;
        remaining(due)?;
        server.child.resume()?;
        let line = rx
            .recv_timeout(remaining(due)?)
            .map_err(|_| "OpenCode server startup failed")?;
        server.addr = endpoint(&line)?;
        if server.request("/api/info", None, false)?.0 != 401 {
            return Err("OpenCode server authentication not enforced".into());
        }
        let info = server.get("/api/info")?;
        if info["pid"] != server.child.pid()
            || info["version"] != "2.4.5"
            || info["urls"] != serde_json::json!([format!("http://{}", server.addr)])
        {
            return Err("unexpected OpenCode server identity".into());
        }
        server.deadline = deadline;
        Ok(server)
    }

    pub fn get(&mut self, path: &str) -> Result<Value> {
        self.request(path, None, true).map(|(_, body)| body)
    }

    pub fn post(&mut self, path: &str, body: &Value) -> Result<Value> {
        self.request(path, Some(body), true).map(|(_, body)| body)
    }

    fn request(&self, path: &str, body: Option<&Value>, auth: bool) -> Result<(u16, Value)> {
        let due = self.deadline.min(Instant::now() + Duration::from_secs(5));
        if !path.starts_with("/api/")
            || path.len() > 4096
            || !path.bytes().all(|b| b.is_ascii_graphic())
        {
            return Err("invalid OpenCode request path".into());
        }
        let method = if body.is_some() { "POST" } else { "GET" };
        let payload = body
            .map(serde_json::to_vec)
            .transpose()?
            .unwrap_or_default();
        if payload.len() > LIMIT {
            return Err("OpenCode request too large".into());
        }
        let credentials = if auth { &self.authorization[..] } else { "" };
        let headers = format!(
            "{method} {path} HTTP/1.1\r\nHost: {}\r\n{credentials}Connection: close\r\n\
             Content-Type: application/json\r\nContent-Length: {}\r\n\r\n",
            self.addr,
            payload.len()
        );
        let mut socket = TcpStream::connect_timeout(&self.addr, remaining(due)?)?;
        // Do not disclose credentials if the original process exited and
        // another listener acquired its port.
        if self.input.is_none() || self.child.exit()?.is_some() {
            return Err("OpenCode server exited".into());
        }
        for mut data in [headers.as_bytes(), &payload] {
            while !data.is_empty() {
                socket.set_write_timeout(Some(remaining(due)?))?;
                let sent = socket.write(data)?;
                if sent == 0 {
                    return Err("OpenCode connection closed".into());
                }
                data = &data[sent..];
            }
        }
        let mut bytes = Vec::new();
        let mut chunk = [0; 8192];
        loop {
            socket.set_read_timeout(Some(remaining(due)?))?;
            let n = socket.read(&mut chunk)?;
            if n == 0 {
                break;
            }
            if bytes.len() + n > LIMIT {
                return Err("OpenCode response too large".into());
            }
            bytes.extend_from_slice(&chunk[..n]);
        }
        remaining(due)?;
        response(&bytes, auth)
    }

    pub fn stop(&mut self) -> Result<()> {
        if self.input.is_some() {
            self.child.settle()?;
            self.input.take();
        }
        Ok(())
    }
}

impl Drop for Server {
    fn drop(&mut self) {
        let _ = self.stop();
    }
}

// The pinned API emits fixed-length JSON or bodyless 204. Reject all other
// framing, including partial responses on disconnect, even for valid JSON.
fn response(bytes: &[u8], auth: bool) -> Result<(u16, Value)> {
    let end = bytes
        .windows(4)
        .position(|w| w == b"\r\n\r\n")
        .filter(|n| *n <= 16384)
        .ok_or("invalid OpenCode headers")?;
    let body = &bytes[end + 4..];
    let mut headers = std::str::from_utf8(&bytes[..end])?.split("\r\n");
    let status = headers
        .next()
        .and_then(|line| line.strip_prefix("HTTP/1.1 "))
        .and_then(|line| line.split(' ').next())
        .and_then(|code| code.parse::<u16>().ok())
        .ok_or("invalid OpenCode response")?;
    if !auth {
        return Ok((status, Value::Null));
    }
    if !matches!(status, 200 | 204) {
        return Err(format!("OpenCode API returned HTTP {status}").into());
    }
    let mut length = None;
    for header in headers {
        let (key, value) = header.split_once(':').ok_or("invalid OpenCode header")?;
        if key.eq_ignore_ascii_case("transfer-encoding") {
            return Err("unexpected OpenCode transfer encoding".into());
        }
        if key.eq_ignore_ascii_case("content-length") {
            if length.is_some() {
                return Err("duplicate OpenCode length".into());
            }
            length = Some(value.trim().parse::<usize>()?);
        }
    }
    if status == 204 && body.is_empty() && length.unwrap_or(0) == 0 {
        return Ok((status, Value::Null));
    }
    if status != 200 || length != Some(body.len()) {
        return Err("invalid OpenCode response length".into());
    }
    let data = serde_json::from_slice(body).map_err(|_| "invalid OpenCode JSON")?;
    Ok((status, data))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_accept_the_announced_loopback_port() {
        for url in [
            "http://localhost:1234",
            "http://127.0.0.1:0",
            "http://127.0.0.1:1234/",
            "http://127.0.0.1:1234@example.com",
            "http://0.0.0.0:1234",
        ] {
            assert!(endpoint(serde_json::json!({"url":url}).to_string().as_bytes()).is_err());
        }
        let addr = endpoint(br#"{"url":"http://127.0.0.1:4321"}"#).unwrap();
        assert_eq!(addr.to_string(), "127.0.0.1:4321");
    }

    #[test]
    fn reject_redirects_truncation_and_ambiguous_framing() {
        for response_bytes in [
            "302 Found\r\nLocation: http://example.com\r\n\r\n",
            "200 OK\r\nContent-Length: 20\r\n\r\n{}",
            "200 OK\r\nContent-Length: 2\r\nContent-Length: 2\r\n\r\n{}",
            "200 OK\r\nTransfer-Encoding: chunked\r\nContent-Length: 2\r\n\r\n{}",
            "204 No Content\r\nContent-Length: 1\r\n\r\n",
        ] {
            assert!(response(format!("HTTP/1.1 {response_bytes}").as_bytes(), true).is_err());
        }
        let empty = response(b"HTTP/1.1 204 No Content\r\n\r\n", true).unwrap();
        assert_eq!(empty, (204, Value::Null));
    }
}
