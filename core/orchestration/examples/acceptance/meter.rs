//! One fresh driver per trial. The driver joins the job before spawning any
//! children and stays there until exit. Closing the handle kills nothing.
use serde_json::{Value, json};
use std::{
    collections::BTreeSet,
    io,
    mem::{size_of, size_of_val, zeroed},
    os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle},
    ptr::{null, null_mut},
    sync::{Arc, mpsc},
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};
use windows_sys::Win32::{
    Foundation::{ERROR_MORE_DATA, FILETIME},
    System::{JobObjects::*, ProcessStatus::*, Threading::*},
};

const INTERVAL: Duration = Duration::from_millis(5);

pub struct Meter {
    job: Arc<OwnedHandle>,
    start_cpu: i64,
    stop: mpsc::Sender<()>,
    sampler: JoinHandle<io::Result<Samples>>,
}

impl Meter {
    pub fn begin() -> io::Result<Self> {
        // Default limits disallow breakaway and allow children to create
        // nested jobs. Fail on incompatible outer jobs, never measure them.
        let job = unsafe {
            let raw = CreateJobObjectW(null(), null());
            if raw.is_null() {
                return Err(io::Error::last_os_error());
            }
            let job = OwnedHandle::from_raw_handle(raw);
            if AssignProcessToJobObject(raw, GetCurrentProcess()) == 0 {
                return Err(io::Error::last_os_error());
            }
            Arc::new(job)
        };
        let (start_cpu, _) = accounting(&job)?;
        let (stop, receiver) = mpsc::channel();
        let sampler_job = job.clone();
        let sampler = thread::Builder::new().spawn(move || sample(&sampler_job, receiver))?;
        Ok(Self {
            job,
            start_cpu,
            stop,
            sampler,
        })
    }

    pub fn finish(self) -> io::Result<Value> {
        let (end_cpu, info) = accounting(&self.job)?;
        drop(self.stop);
        let samples = self
            .sampler
            .join()
            .map_err(|_| io::Error::other("sampler panicked"))??;
        Ok(json!({
            "cpu_ms": (end_cpu - self.start_cpu).max(0) as f64 / 10_000.0,
            "processes": info.TotalProcesses - 1,
            "active_end": info.ActiveProcesses - 1,
            "peak_ws_bytes": samples.peak,
            "ws_samples": samples.count,
            "sampled_pids": samples.pids,
            "ws_skipped_reads": samples.skipped,
            "ws_interval_ms": INTERVAL.as_millis(),
            "ws_max_gap_ms": samples.max_gap.as_secs_f64() * 1000.0,
            "ws_limitations": "Sequential samples can miss short peaks or exited processes and count shared pages per process."
        }))
    }
}

// The kernel retains CPU totals for exited children. Remove the driver's
// kernel and user time, including the sampling thread, in the same 100 ns units.
fn accounting(job: &OwnedHandle) -> io::Result<(i64, JOBOBJECT_BASIC_ACCOUNTING_INFORMATION)> {
    fn ticks(time: FILETIME) -> i64 {
        (i64::from(time.dwHighDateTime) << 32) | i64::from(time.dwLowDateTime)
    }
    unsafe {
        let mut info: JOBOBJECT_BASIC_ACCOUNTING_INFORMATION = zeroed();
        let [mut created, mut exited, mut kernel, mut user]: [FILETIME; 4] = zeroed();
        if QueryInformationJobObject(
            job.as_raw_handle(),
            JobObjectBasicAccountingInformation,
            (&raw mut info).cast(),
            size_of_val(&info) as u32,
            null_mut(),
        ) == 0
            || GetProcessTimes(
                GetCurrentProcess(),
                &mut created,
                &mut exited,
                &mut kernel,
                &mut user,
            ) == 0
        {
            return Err(io::Error::last_os_error());
        }
        let cpu = info.TotalKernelTime + info.TotalUserTime - ticks(kernel) - ticks(user);
        Ok((cpu, info))
    }
}

#[derive(Default)]
struct Samples {
    pids: BTreeSet<u32>,
    peak: u64,
    count: u64,
    skipped: u64,
    max_gap: Duration,
}

fn sample(job: &OwnedHandle, stop: mpsc::Receiver<()>) -> io::Result<Samples> {
    let mut samples = Samples::default();
    let mut buffer = vec![0usize; 32];
    let mut previous = Instant::now();
    while matches!(stop.try_recv(), Err(mpsc::TryRecvError::Empty)) {
        let now = Instant::now();
        samples.max_gap = samples.max_gap.max(now - previous);
        previous = now;
        let mut total = 0;
        for &pid in process_ids(job, &mut buffer)? {
            if pid != std::process::id() as usize {
                match working_set(job, pid as u32) {
                    Some(bytes) => {
                        total += bytes;
                        samples.pids.insert(pid as u32);
                    }
                    None => samples.skipped += 1,
                }
            }
        }
        samples.peak = samples.peak.max(total);
        samples.count += 1;
        thread::sleep(INTERVAL.saturating_sub(now.elapsed()));
    }
    Ok(samples)
}

fn process_ids<'a>(job: &OwnedHandle, buffer: &'a mut Vec<usize>) -> io::Result<&'a [usize]> {
    // The variable-length list follows two DWORDs, aligned for ULONG_PTR.
    const HEADER: usize = size_of::<JOBOBJECT_BASIC_PROCESS_ID_LIST>() / size_of::<usize>() - 1;
    loop {
        let ok = unsafe {
            QueryInformationJobObject(
                job.as_raw_handle(),
                JobObjectBasicProcessIdList,
                buffer.as_mut_ptr().cast(),
                size_of_val(buffer.as_slice()) as u32,
                null_mut(),
            )
        };
        if ok != 0 {
            let list = unsafe { &*buffer.as_ptr().cast::<JOBOBJECT_BASIC_PROCESS_ID_LIST>() };
            if list.NumberOfAssignedProcesses as usize <= buffer.len() - HEADER {
                return Ok(&buffer[HEADER..HEADER + list.NumberOfProcessIdsInList as usize]);
            }
        } else {
            let error = io::Error::last_os_error();
            if error.raw_os_error() != Some(ERROR_MORE_DATA as i32) {
                return Err(error);
            }
        }
        buffer.resize(buffer.len() * 2, 0);
    }
}

fn working_set(job: &OwnedHandle, pid: u32) -> Option<u64> {
    unsafe {
        let raw = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
        if raw.is_null() {
            return None;
        }
        let process = OwnedHandle::from_raw_handle(raw);
        // The original process could have exited and its PID been reused.
        let mut member = 0;
        if IsProcessInJob(process.as_raw_handle(), job.as_raw_handle(), &mut member) == 0
            || member == 0
        {
            return None;
        }
        let mut counters: PROCESS_MEMORY_COUNTERS = zeroed();
        let size = size_of_val(&counters) as u32;
        (K32GetProcessMemoryInfo(process.as_raw_handle(), &mut counters, size) != 0)
            .then_some(counters.WorkingSetSize as u64)
    }
}
