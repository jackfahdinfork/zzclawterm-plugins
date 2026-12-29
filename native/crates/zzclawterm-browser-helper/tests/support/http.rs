use super::Server;
use std::io::{Read, Write};
use std::net::TcpListener;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

pub fn read_headers(mut stream: impl Read) -> Option<String> {
    let mut bytes = [0u8; 8192];
    let mut used = 0;
    while used < bytes.len() {
        let count = stream.read(&mut bytes[used..]).ok()?;
        if count == 0 {
            break;
        }
        used += count;
        if let Some(end) = bytes[..used]
            .windows(4)
            .position(|part| part == b"\r\n\r\n")
        {
            return Some(String::from_utf8_lossy(&bytes[..end]).into_owned());
        }
    }
    None
}

pub fn server(reply: impl Fn(&str) -> String + Send + 'static) -> (String, Server) {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    listener.set_nonblocking(true).unwrap();
    let url = format!("http://{}/", listener.local_addr().unwrap());
    let stop = Arc::new(AtomicBool::new(false));
    let stopped = stop.clone();
    let handle = std::thread::spawn(move || {
        while !stopped.load(Ordering::Acquire) {
            if let Ok((mut stream, _)) = listener.accept() {
                // Windows inherits the listener's nonblocking mode. A preconnection
                // is not yet a request, and headers can span multiple packets.
                stream.set_nonblocking(false).unwrap();
                stream
                    .set_read_timeout(Some(Duration::from_secs(1)))
                    .unwrap();
                stream
                    .set_write_timeout(Some(Duration::from_secs(1)))
                    .unwrap();
                if let Some(headers) = read_headers(&mut stream) {
                    let response = reply(&headers);
                    let _ = stream.write_all(response.as_bytes());
                }
            } else {
                std::thread::sleep(Duration::from_millis(10));
            }
        }
    });
    (
        url,
        Server {
            stop,
            handle: Some(handle),
        },
    )
}
