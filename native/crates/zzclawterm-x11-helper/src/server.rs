use crate::process::OwnedChild;
use std::fs::File;
use std::io::{self, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::process::{Command as ProcessCommand, Stdio};
use std::sync::{
    Arc,
    atomic::{AtomicBool, Ordering},
};
use std::time::{Duration, Instant};
use zeroize::Zeroizing;
use zzclawterm_native_protocol::secret::SecretString;
use zzclawterm_native_protocol::x11::{self, Command, Event, Failure, X11_PROTOCOL_VERSION};

const MAX_DISPLAY_ATTEMPTS: u16 = 32;

fn display_candidates() -> impl Iterator<Item = u16> {
    0..MAX_DISPLAY_ATTEMPTS
}

fn authority(file: &mut File, display: u16, cookie: &[u8]) -> io::Result<()> {
    file.write_all(&65535u16.to_be_bytes())?; // FamilyWild, private file scoped to this instance.
    for field in [
        &[][..],
        display.to_string().as_bytes(),
        b"MIT-MAGIC-COOKIE-1",
        cookie,
    ] {
        file.write_all(&(field.len() as u16).to_be_bytes())?;
        file.write_all(field)?;
    }
    file.sync_all()
}

fn accepts(display: u16, cookie: &[u8]) -> bool {
    let Ok(mut stream) = TcpStream::connect_timeout(
        &([127, 0, 0, 1], 6000 + display).into(),
        Duration::from_millis(100),
    ) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(500)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(500)));
    let mut packet = Zeroizing::new(vec![b'l', 0, 11, 0, 0, 0, 18, 0, 16, 0, 0, 0]);
    packet.extend_from_slice(b"MIT-MAGIC-COOKIE-1\0\0");
    packet.extend_from_slice(cookie);
    let mut header = [0; 8];
    stream.write_all(&packet).is_ok() && stream.read_exact(&mut header).is_ok() && header[0] == 1
}

pub(super) fn run(options: x11::LaunchOptions) -> io::Result<()> {
    let stopped = Arc::new(AtomicBool::new(false));
    let signal = stopped.clone();
    // EOF also stops the server after a parent crash. The parent's Job Object
    // covers a stuck reader/helper, including descendants with inherited pipes.
    std::thread::spawn(move || {
        let _ = x11::read::<Command>(&mut std::io::stdin().lock());
        signal.store(true, Ordering::Release);
    });
    let root = std::env::current_exe()?
        .parent()
        .ok_or_else(|| io::Error::other("Missing component root"))?
        .join("vcxsrv");
    let executable = options
        .executable
        .clone()
        .unwrap_or_else(|| root.join("vcxsrv.exe"));
    if !executable.is_absolute()
        || !executable.is_file()
        || !executable
            .extension()
            .is_some_and(|ext| ext.eq_ignore_ascii_case("exe"))
        || (options.dpi != 0 && !(48..=768).contains(&options.dpi))
    {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "Invalid X Server configuration",
        ));
    }
    let private = tempfile::Builder::new()
        .prefix("zzclawterm-x11-")
        .tempdir()?;
    let mut cookie = Zeroizing::new([0u8; 16]);
    getrandom::fill(cookie.as_mut()).map_err(|_| io::Error::other("Random source unavailable"))?;
    let mut active = None;
    // Match the normal X11 convention: use :0 when it is available, then
    // continue with the first free display number. The per-port lock and the
    // listener probe still protect against other helper instances and external
    // X servers occupying a display.
    for display in display_candidates() {
        if stopped.load(Ordering::Acquire) {
            return Ok(());
        }
        // A held per-port file lock coordinates all ZzClawTerm helper instances;
        // the server's bind remains authoritative against external processes.
        let lock_path = std::env::temp_dir().join(format!("zzclawterm-x11-display-{display}.lock"));
        let lock = File::options()
            .read(true)
            .write(true)
            .create(true)
            .truncate(false)
            .open(lock_path)?;
        if lock.try_lock().is_err() {
            continue;
        }
        if TcpListener::bind((std::net::Ipv4Addr::LOCALHOST, 6000 + display)).is_err() {
            continue;
        }
        let auth_path = private.path().join(format!("authority-{display}"));
        let mut auth = crate::private_file::create_private_file(&auth_path)?;
        authority(&mut auth, display, cookie.as_ref())?;
        drop(auth);
        let mut command = ProcessCommand::new(&executable);
        command
            .current_dir(executable.parent().expect("absolute executable path"))
            .arg(format!(":{display}"))
            .args(options.arguments())
            .arg("-auth")
            .arg(auth_path)
            .args(["-logfile", "NUL"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        // Do not load the user's Xauthority, X0.hosts or XWin configuration.
        command.env("HOME", private.path()).env(
            "XAUTHORITY",
            private.path().join(format!("authority-{display}")),
        );
        let mut child = OwnedChild::spawn(&mut command)?;
        let deadline = Instant::now() + Duration::from_secs(10);
        while Instant::now() < deadline && !stopped.load(Ordering::Acquire) {
            if child.child_mut().try_wait()?.is_some() {
                break;
            }
            if accepts(display, cookie.as_ref()) {
                let mut wrong = Zeroizing::new(*cookie);
                wrong[0] ^= 255;
                if accepts(display, wrong.as_ref()) {
                    return Err(io::Error::other("X11 authentication enforcement failed"));
                }
                active = Some((child, lock, display));
                break;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        if active.is_some() {
            break;
        }
    }
    let Some((mut child, _lock, display)) = active else {
        return Err(io::Error::other("X11 startup failed"));
    };
    let hex = SecretString::new(
        cookie
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect::<String>(),
    );
    x11::write(
        &mut std::io::stdout().lock(),
        &Event::Ready {
            version: X11_PROTOCOL_VERSION,
            display,
            cookie: hex,
        },
    )?;
    while !stopped.load(Ordering::Acquire) {
        if child.child_mut().try_wait()?.is_some() {
            x11::write(
                &mut std::io::stdout().lock(),
                &Event::Failed {
                    kind: Failure::ServerExited,
                },
            )?;
            return Ok(());
        }
        std::thread::sleep(Duration::from_millis(25));
    }
    child.terminate();
    x11::write(&mut std::io::stdout().lock(), &Event::Stopped)
}

#[cfg(test)]
mod tests {
    #[test]
    fn display_candidates_start_at_zero() {
        assert_eq!(super::display_candidates().next(), Some(0));
    }

    #[test]
    fn display_candidates_fall_back_in_order() {
        let occupied = [0, 1];
        assert_eq!(
            super::display_candidates().find(|display| !occupied.contains(display)),
            Some(2)
        );
    }
}
