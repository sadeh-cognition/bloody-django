"""Compare Django and Blood mail received by one disposable local server."""
import asyncio
from email import policy
from email.parser import BytesParser
from importlib.metadata import version
import json
import os
import ssl
from pathlib import Path
import subprocess
import tempfile

from aiosmtpd.smtp import SMTP
from django.conf import settings
from django.core.mail import EmailMessage, EmailMultiAlternatives
from django.core.mail.backends.smtp import EmailBackend

import smtp_ports

HOST = "127.0.0.1"
PROBE = r'''namespace briar

test "send three MIME messages over the same SMTP connection" {
    provide { std.sys.Host,std.tasks.PoolTasks } {
      provide { PROVIDER } {
        CERTIFICATE
        let session = SmtpBackend.new(SmtpSettings { host: "127.0.0.1",port: PORT,use_ssl: ENCRYPTED,timeout: .Some(10) })?
        defer SmtpBackend.dispose(move session)
        assert session.open()? == .Some(true)
        let info = session.connection() ?? fail SmtpError.Disconnected
        assert info.verified == ENCRYPTED && info.connected
        let first = EmailMessage {
            from_email: "Polls <polls@example.com>",to: ["reader@example.com"],
            cc: ["copy@example.com"],bcc: ["archive@example.com"],reply_to: ["reply@example.com"],
            subject: "Café results",body: "line one\n.\n..line three\nfin\n"
        }
        let second = EmailMessage {
            from_email: "polls@example.com",to: ["reader@bücher.example"],
            subject: "第二",body: "Voting closes at noon.\nÜberprüfung."
        }
        assert session.send_messages([first])? == 1
        assert session.open()? == .Some(false)
        assert session.send_messages([second])? == 1
        let third = EmailMessage {
            from_email: "polls@example.com",to: ["reader@example.com"],
            subject: "附件",body: "Résultat.\n."
        }
        third.attach_alternative(.Some(.Text("<p>Résultat.</p>")),.Some("text/html"))?
        third.attach("résumé.bin",.Some(.Bytes(std.bytes.of_str("a\0b"))),"application/octet-stream")?
        assert session.send_messages([third])? == 1
        session.close()?
        assert session.connection().is_none()
      }
    }
}
'''


class Receiver:
    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):
        # Keep the actual session alive. A reused memory address alone
        # would not establish that the TCP connection was reused.
        self.messages.append((session, envelope))
        return "250 OK"

    def snapshot(self, seven_bit=False):
        if len(self.messages) != 3 or len({id(session) for session, _ in self.messages}) != 1:
            raise ValueError("Expected three deliveries on one connection")
        results = []
        for _, envelope in self.messages:
            data = envelope.original_content
            if seven_bit and not data.isascii():
                raise ValueError("Non-ASCII octets in 7-bit relay mode")
            text = data.replace(b"\r\n", b"")
            if not data.endswith(b"\r\n") or b"\n" in text or b"\r" in text:
                raise ValueError("Incorrect SMTP line endings")
            mail = BytesParser(policy=policy.default).parsebytes(data)
            if mail.defects or "Bcc" in mail or b"archive@example.com" in data:
                raise ValueError("Invalid MIME or exposed blind recipient")
            visible = tuple((name, tuple((a.display_name, a.addr_spec) for a in mail[name].addresses))
                            for name in ("From", "To", "Cc", "Reply-To") if mail[name] is not None)
            parts = []
            for part in mail.walk():
                if part.defects:
                    raise ValueError("Malformed MIME part")
                content = None if part.is_multipart() else part.get_content()
                if isinstance(content, str):
                    content = content.replace("\r\n", "\n")
                parts.append((part.get_content_type(), part.get_filename(), content))
            results.append((envelope.mail_from, tuple(envelope.rcpt_tos), visible, str(mail["Subject"]),
                            parts))
        self.messages.clear()
        return results


def reference(port, ca):
    backend = EmailBackend(host=HOST, port=port, username="", password="", timeout=10, use_ssl=bool(ca))
    if ca:
        backend.ssl_context = ssl.create_default_context(cafile=str(ca))
    with backend:
        first = EmailMessage("Café results", "line one\n.\n..line three\nfin\n",
                             "Polls <polls@example.com>", ["reader@example.com"],
                             cc=["copy@example.com"], bcc=["archive@example.com"], reply_to=["reply@example.com"])
        second = EmailMessage("第二", "Voting closes at noon.\nÜberprüfung.",
                              "polls@example.com", ["reader@bücher.example"])
        third = EmailMultiAlternatives("附件", "Résultat.\n.", "polls@example.com", ["reader@example.com"])
        third.attach_alternative("<p>Résultat.</p>", "text/html")
        third.attach("résumé.bin", b"a\x00b", "application/octet-stream")
        if any(backend.send_messages([m]) != 1 for m in (first, second, third)):
            raise ValueError("Incomplete Django delivery")


def native(port, root, ca):
    client = PROBE.replace("ENCRYPTED", "true" if ca else "false")
    if ca:
        trust = json.dumps(ca.read_text(encoding="ascii"))
        client = client.replace("PROVIDER", "std.sys.TlsRoots.Test,SmtpImplicitLoopback")
        client = client.replace("CERTIFICATE", f"std.sys.TlsRoots.Test.set_pem(std.bytes.of_str({trust}))")
        client += """
test "the local relay certificate is rejected without its test CA" {
    provide { std.sys.Host,std.tasks.PoolTasks,SmtpImplicitLoopback } {
        let session = SmtpBackend.new(SmtpSettings {
            host: "127.0.0.1",port: PORT,use_ssl: true,timeout: .Some(10)
        })?
        defer SmtpBackend.dispose(move session)
        assert (try session.open()) == .Err(SmtpError.Tls)
        assert session.connection().is_none()
    }
}
"""
    else:
        client = client.replace("PROVIDER", "SmtpLoopback").replace("CERTIFICATE", "")
    (root / "interoperability_tests.blood").write_text(client.replace("port: PORT", f"port: {port}"),
                                                      encoding="utf-8")
    subprocess.run(["blood", "test", "--frozen", "--engine", "native", "interoperability_tests.blood"],
                   cwd=root, env={**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}, check=True, timeout=360)


def certificates(directory):
    # All keys are disposable. Only the public root goes into the test
    # fixture. No certificate gets installed in an OS trust store.
    def run(*args):
        subprocess.run(["openssl", *args], cwd=directory, check=True, timeout=30,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    key = ["-newkey", "rsa:2048", "-nodes", "-sha256"]
    run("req", "-x509", *key, "-days", "1", "-subj", "/CN=Briar local test CA",
        "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
        "-keyout", "ca.key", "-out", "ca.pem")
    run("req", "-new", *key, "-subj", "/CN=localhost", "-keyout", "relay.key", "-out", "relay.csr")
    (directory / "ext").write_text("basicConstraints=critical,CA:FALSE\n"
                                   "subjectAltName=IP:127.0.0.1,DNS:localhost\n"
                                   "keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n")
    run("x509", "-req", "-in", "relay.csr", "-days", "1", "-CA", "ca.pem", "-CAkey", "ca.key",
        "-CAcreateserial", "-extfile", "ext", "-out", "relay.pem")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(directory / "relay.pem", directory / "relay.key")
    return context, directory / "ca.pem"


async def compare(root, context=None, ca=None):
    receiver = Receiver()
    loop = asyncio.get_running_loop()
    # Let the OS choose and bind the port in one operation.
    async with await loop.create_server(lambda: SMTP(receiver, hostname="localhost"), HOST, 0, ssl=context) as server:
        port = server.sockets[0].getsockname()[1]
        await asyncio.to_thread(reference, port, ca)
        expected = receiver.snapshot()
        if (expected[0][1] != ("reader@example.com", "copy@example.com", "archive@example.com")
                or expected[0][-1][0][-1] != "line one\n.\n..line three\nfin\n"
                or expected[2][-1][-1] != ("application/octet-stream", "résumé.bin", b"a\x00b")
                or expected[1][1] != ("reader@xn--bcher-kva.example",)
                or expected[1][-1][0][-1] != "Voting closes at noon.\nÜberprüfung.\n"):
            raise ValueError("Unexpected Django envelope or payload")
        await asyncio.to_thread(native, port, root, ca)
        actual = receiver.snapshot(seven_bit=True)
        if actual != expected:
            for i, (a, b) in enumerate(zip(actual, expected), start=1):
                for key, x, y in zip(("sender", "recipients", "headers", "subject", "body"), a, b):
                    if x != y:
                        raise ValueError(f"Delivery {i} differs in {key}: {x!r} vs Django {y!r}")
            raise ValueError("SMTP delivery mismatch")
    mode = "implicit TLS 1.3" if ca else "plaintext"
    if ca:
        print("PASS The test relay was refused with the ordinary system roots.")
    print(f"PASS Django and Blood each reused one {mode} loopback session for three deliveries.")
    print("Matched envelopes, decoded headers, Unicode payloads, multipart structure, attachments, IDNA, dot lines, CRLF and Bcc privacy.")


if __name__ == "__main__":
    if version("aiosmtpd") != smtp_ports.AIOSMTPD or version("Django") != "5.2.20":
        raise SystemExit("Install the pinned Django and aiosmtpd versions first.")
    settings.configure(DEFAULT_CHARSET="utf-8", EMAIL_USE_TLS=False, EMAIL_USE_SSL=False,
                       EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD="")
    with tempfile.TemporaryDirectory(prefix="briar-smtp-cross-") as directory:
        workspace = Path(directory) / "native"
        smtp_ports.prepare(workspace)
        asyncio.run(compare(workspace))
        asyncio.run(compare(workspace, *certificates(Path(directory))))
