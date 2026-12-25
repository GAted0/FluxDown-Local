//! Local HTTP proxy that enforces the yt-dlp public-target policy per
//! connection/request and optionally chains to a user-supplied HTTP proxy.

use std::net::{IpAddr, SocketAddr};
use std::time::Duration;

use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio_util::sync::CancellationToken;

const MAX_HEADERS: usize = 32 * 1024;
const CONNECT_TIMEOUT: Duration = Duration::from_secs(15);

#[derive(Clone, Copy)]
pub(crate) struct TargetPolicy {
    allow_loopback: bool,
}

impl TargetPolicy {
    pub(crate) fn public() -> Self {
        Self {
            allow_loopback: false,
        }
    }

    #[cfg(test)]
    pub(crate) fn test_allow_loopback() -> Self {
        Self {
            allow_loopback: true,
        }
    }

    fn allows(self, host: &str) -> bool {
        let host = host.trim_matches(['[', ']']);
        if self.allow_loopback
            && (host.eq_ignore_ascii_case("localhost")
                || host.ends_with(".localhost")
                || host
                    .parse::<IpAddr>()
                    .is_ok_and(|ip| ip.is_loopback()))
        {
            return true;
        }
        crate::components::is_public_target_host(host)
    }
}

#[derive(Clone)]
pub(crate) struct UpstreamProxy {
    host: String,
    port: u16,
    authorization: Option<String>,
}

impl UpstreamProxy {
    pub(crate) fn parse(raw: &str) -> Result<Self, String> {
        let parsed = url::Url::parse(raw).map_err(|_| "invalid proxy URL".to_owned())?;
        if parsed.scheme() != "http" {
            return Err("only http upstream proxies are supported by the local filter".to_owned());
        }
        let host = parsed
            .host_str()
            .ok_or_else(|| "proxy URL has no host".to_owned())?
            .to_owned();
        let port = parsed
            .port_or_known_default()
            .ok_or_else(|| "proxy URL has no port".to_owned())?;
        let authorization = if parsed.username().is_empty() {
            None
        } else {
            use base64::Engine as _;
            let credentials = format!("{}:{}", parsed.username(), parsed.password().unwrap_or(""));
            Some(format!(
                "Basic {}",
                base64::engine::general_purpose::STANDARD.encode(credentials)
            ))
        };
        Ok(Self {
            host,
            port,
            authorization,
        })
    }
}

pub(crate) struct TargetFilterProxy {
    address: SocketAddr,
    cancel: CancellationToken,
    task: tokio::task::JoinHandle<()>,
}

impl Drop for TargetFilterProxy {
    fn drop(&mut self) {
        self.cancel.cancel();
        self.task.abort();
    }
}

impl TargetFilterProxy {
    pub(crate) async fn start(
        upstream: Option<UpstreamProxy>,
        policy: TargetPolicy,
    ) -> std::io::Result<Self> {
        let listener = TcpListener::bind(("127.0.0.1", 0)).await?;
        let address = listener.local_addr()?;
        let cancel = CancellationToken::new();
        let task_cancel = cancel.clone();
        let task = tokio::spawn(async move {
            loop {
                let accepted = tokio::select! {
                    _ = task_cancel.cancelled() => break,
                    result = listener.accept() => result,
                };
                let Ok((client, _)) = accepted else {
                    break;
                };
                let upstream = upstream.clone();
                tokio::spawn(async move {
                    let _ = handle(client, upstream, policy).await;
                });
            }
        });
        Ok(Self {
            address,
            cancel,
            task,
        })
    }

    pub(crate) fn url(&self) -> String {
        format!("http://{}", self.address)
    }
}

async fn read_head(stream: &mut TcpStream) -> std::io::Result<(Vec<u8>, Vec<u8>)> {
    let mut raw = Vec::new();
    let mut buffer = [0_u8; 4096];
    loop {
        let read = stream.read(&mut buffer).await?;
        if read == 0 {
            return Err(std::io::Error::new(
                std::io::ErrorKind::UnexpectedEof,
                "proxy client closed before headers",
            ));
        }
        raw.extend_from_slice(&buffer[..read]);
        if let Some(end) = raw.windows(4).position(|window| window == b"\r\n\r\n") {
            let rest = raw.split_off(end + 4);
            return Ok((raw, rest));
        }
        if raw.len() > MAX_HEADERS {
            return Err(std::io::Error::new(
                std::io::ErrorKind::InvalidData,
                "proxy headers too large",
            ));
        }
    }
}

fn first_line(head: &[u8]) -> Option<(&str, &str)> {
    let text = std::str::from_utf8(head).ok()?;
    let mut parts = text.split_whitespace();
    let _method = parts.next()?;
    let target = parts.next()?;
    Some((_method, target))
}

fn split_authority(authority: &str) -> Option<(String, u16)> {
    if let Some(rest) = authority.strip_prefix('[') {
        let (host, port) = rest.split_once("]:")?;
        return Some((host.to_owned(), port.parse().ok()?));
    }
    let (host, port) = authority.rsplit_once(':')?;
    Some((host.to_owned(), port.parse().ok()?))
}

async fn connect_target(
    host: &str,
    port: u16,
    upstream: Option<&UpstreamProxy>,
) -> std::io::Result<TcpStream> {
    let (connect_host, connect_port) = upstream.map_or((host, port), |proxy| {
        (proxy.host.as_str(), proxy.port)
    });
    match tokio::time::timeout(
        CONNECT_TIMEOUT,
        TcpStream::connect((connect_host, connect_port)),
    )
    .await
    {
        Ok(Ok(stream)) => Ok(stream),
        Ok(Err(error)) => Err(error),
        Err(_) => Err(std::io::Error::new(
            std::io::ErrorKind::TimedOut,
            "proxy connect timed out",
        )),
    }
}

async fn rejected(mut client: TcpStream, status: &str) -> std::io::Result<()> {
    client
        .write_all(format!("HTTP/1.1 {status}\r\nConnection: close\r\n\r\n").as_bytes())
        .await?;
    let _ = client.shutdown().await;
    Ok(())
}

async fn handle(
    mut client: TcpStream,
    upstream: Option<UpstreamProxy>,
    policy: TargetPolicy,
) -> std::io::Result<()> {
    let (head, rest) = read_head(&mut client).await?;
    let Some((method, target)) = first_line(&head) else {
        return rejected(client, "400 Bad Request").await;
    };
    if method.eq_ignore_ascii_case("CONNECT") {
        let Some((host, port)) = split_authority(target) else {
            return rejected(client, "400 Bad Request").await;
        };
        if !policy.allows(&host) {
            return rejected(client, "403 Forbidden").await;
        }
        let mut server = match connect_target(&host, port, upstream.as_ref()).await {
            Ok(server) => server,
            Err(_) => return rejected(client, "502 Bad Gateway").await,
        };
        if let Some(proxy) = upstream.as_ref() {
            let mut request = format!("CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n");
            if let Some(auth) = &proxy.authorization {
                request.push_str(&format!("Proxy-Authorization: {auth}\r\n"));
            }
            request.push_str("\r\n");
            if server.write_all(request.as_bytes()).await.is_err() {
                return rejected(client, "502 Bad Gateway").await;
            }
            let (reply, _) = match read_head(&mut server).await {
                Ok(reply) => reply,
                Err(_) => return rejected(client, "502 Bad Gateway").await,
            };
            let ok = std::str::from_utf8(&reply)
                .is_ok_and(|text| text.starts_with("HTTP/1.1 200"));
            if !ok {
                return rejected(client, "502 Bad Gateway").await;
            }
        }
        client
            .write_all(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            .await?;
        let _ = tokio::io::copy_bidirectional(&mut client, &mut server).await;
        return Ok(());
    }

    let Ok(url) = url::Url::parse(target) else {
        return rejected(client, "400 Bad Request").await;
    };
    if !matches!(url.scheme(), "http" | "https")
        || !url
            .host_str()
            .is_some_and(|host| policy.allows(host))
    {
        return rejected(client, "403 Forbidden").await;
    }
    let Some(host) = url.host_str() else {
        return rejected(client, "400 Bad Request").await;
    };
    let port = url.port_or_known_default().unwrap_or(80);
    let mut server = match connect_target(host, port, upstream.as_ref()).await {
        Ok(server) => server,
        Err(_) => return rejected(client, "502 Bad Gateway").await,
    };
    if let Some(proxy) = upstream.as_ref() {
        let mut forwarded = head.clone();
        if let Some(auth) = &proxy.authorization {
            let insert = format!("Proxy-Authorization: {auth}\r\n");
            if let Some(end) = forwarded.windows(4).position(|window| window == b"\r\n\r\n") {
                forwarded.splice(end..end, insert.bytes());
            }
        }
        server.write_all(&forwarded).await?;
    } else {
        let text = String::from_utf8_lossy(&head);
        let mut lines = text.split_inclusive("\r\n");
        let first = lines.next().unwrap_or_default();
        let mut parts = first.split_whitespace();
        let verb = parts.next().unwrap_or("GET");
        let _absolute = parts.next().unwrap_or("/");
        let version = parts.next().unwrap_or("HTTP/1.1");
        let path = url.path();
        let query = url.query().map_or_else(String::new, |query| format!("?{query}"));
        let rewritten = format!("{verb} {path}{query} {version}\r\n");
        server.write_all(rewritten.as_bytes()).await?;
        for line in lines {
            server.write_all(line.as_bytes()).await?;
        }
    }
    server.write_all(&rest).await?;
    let _ = tokio::io::copy_bidirectional(&mut client, &mut server).await;
    Ok(())
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used)]
mod tests {
    use super::*;
    use tokio::io::{AsyncReadExt, AsyncWriteExt};
    use tokio::net::TcpListener;

    async fn round_trip(proxy: SocketAddr, request: &str) -> String {
        let mut client = TcpStream::connect(proxy).await.expect("proxy connect");
        client
            .write_all(request.as_bytes())
            .await
            .expect("proxy request");
        let mut response = Vec::new();
        client
            .read_to_end(&mut response)
            .await
            .expect("proxy response");
        String::from_utf8_lossy(&response).into_owned()
    }

    #[tokio::test]
    async fn filter_proxy_forwards_allowed_loopback_and_blocks_private_target() {
        let listener = TcpListener::bind("127.0.0.1:0").await.expect("target");
        let target = listener.local_addr().expect("target addr");
        let target_task = tokio::spawn(async move {
            let (mut stream, _) = listener.accept().await.expect("accept");
            let mut buffer = [0_u8; 2048];
            let read = stream.read(&mut buffer).await.expect("read");
            assert!(String::from_utf8_lossy(&buffer[..read]).starts_with("GET /ok "));
            stream
                .write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
                .await
                .expect("write");
        });
        let proxy = TargetFilterProxy::start(None, TargetPolicy::test_allow_loopback())
            .await
            .expect("proxy");
        let allowed = round_trip(
            proxy.address,
            &format!(
                "GET http://127.0.0.1:{}/ok HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
                target.port()
            ),
        )
        .await;
        assert!(allowed.starts_with("HTTP/1.1 200 OK"), "{allowed}");
        target_task.await.expect("target task");

        let blocked = round_trip(
            proxy.address,
            "GET http://10.0.0.1:9/blocked HTTP/1.1\r\nHost: 10.0.0.1\r\n\r\n",
        )
        .await;
        assert!(blocked.starts_with("HTTP/1.1 403 Forbidden"), "{blocked}");
    }

    #[tokio::test]
    async fn filter_proxy_reports_unavailable_and_working_upstream_proxy() {
        let refused = UpstreamProxy::parse("http://127.0.0.1:1").expect("refused proxy");
        let bad = TargetFilterProxy::start(Some(refused), TargetPolicy::test_allow_loopback())
            .await
            .expect("bad proxy");
        let response = round_trip(
            bad.address,
            "GET http://example.test/file HTTP/1.1\r\nHost: example.test\r\n\r\n",
        )
        .await;
        assert!(response.starts_with("HTTP/1.1 502"), "{response}");

        let upstream = TcpListener::bind("127.0.0.1:0").await.expect("upstream");
        let upstream_addr = upstream.local_addr().expect("upstream addr");
        let upstream_task = tokio::spawn(async move {
            let (mut stream, _) = upstream.accept().await.expect("accept upstream");
            let mut buffer = [0_u8; 2048];
            let _ = stream.read(&mut buffer).await.expect("read upstream");
            stream
                .write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
                .await
                .expect("write upstream");
        });
        let good_upstream =
            UpstreamProxy::parse(&format!("http://{}", upstream_addr)).expect("good upstream");
        let good =
            TargetFilterProxy::start(Some(good_upstream), TargetPolicy::test_allow_loopback())
                .await
                .expect("good proxy");
        let response = round_trip(
            good.address,
            "GET http://example.test/file HTTP/1.1\r\nHost: example.test\r\nConnection: close\r\n\r\n",
        )
        .await;
        assert!(response.starts_with("HTTP/1.1 200 OK"), "{response}");
        upstream_task.await.expect("upstream task");
    }
}
