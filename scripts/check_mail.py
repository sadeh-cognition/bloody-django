"""Parse a native MailDelivery independently without contacting a mail server."""
import re
import subprocess
import tempfile
from email import policy
from email.parser import BytesParser
from pathlib import Path

from check_storage import copy_framework

CASE = "host_mail_tests.blood"
BLOOD = r'''namespace briar

test "write MIME fixture for the independent mail reader" {
    provide { std.sys.Host } {
        let email = EmailMessage { subject: "Chère maman", body: std.text.repeat("В южных морях ",60),
            from_email: "\"Firstname Sürname\" <from@example.com>", to: ["to@öäü.com"], bcc: ["staff@example.com"] }
        email.attach_alternative(.Some(.Text("<p>Hello</p>")),.Some("text/html"))?
        email.attach("une pièce jointe.pdf",.Some(.Bytes([0,255,1,2,3])),"application/pdf")?
        email.attach_message(EmailMessage { subject: "child", body: "nested" })?
        let delivery = email.prepare()?
        assert delivery.recipients.contains("staff@example.com")
        let wire = delivery.mime.as_string()
        std.sys.Fs.write("@ROOT@/message.eml",std.bytes.of_str(wire))?
    }
}
'''


def verify(data: bytes) -> None:
    if not __debug__:
        raise RuntimeError("The mail checks require Python assertions")
    message = BytesParser(policy=policy.default).parsebytes(data)
    assert b"staff@example.com" not in data and "Bcc" not in message
    assert b"\r\n\r\n" in data
    assert all(len(line) <= 998 and b"\r" not in line and b"\n" not in line for line in data.split(b"\r\n"))
    assert message["Subject"] == "Chère maman"
    assert message["From"] == "Firstname Sürname <from@example.com>"
    assert message["To"] == "to@xn--4ca9at.com"
    assert message["Date"].datetime and message["Message-ID"]
    assert [part.get_content_type() for part in message.walk()] == [
        "multipart/mixed", "multipart/alternative", "text/plain", "text/html",
        "application/pdf", "message/rfc822", "text/plain",
    ]
    assert message.get_body(("plain",)).get_content() == "В южных морях " * 60
    assert message.get_body(("html",)).get_content() == "<p>Hello</p>"
    pdf, forwarded = message.iter_attachments()
    assert pdf.get_filename() == "une pièce jointe.pdf"
    assert pdf.get_content() == bytes([0, 255, 1, 2, 3])
    assert forwarded.get_content()["Subject"] == "child"
    assert forwarded.get_content().get_content() == "nested"
    assert all(not part.defects for part in message.walk())


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="briar-mail-", dir="/tmp") as directory:
        root = Path(directory).resolve(strict=True)
        if not re.fullmatch(r"/tmp/briar-mail-[a-zA-Z0-9_-]+", str(root)):
            raise RuntimeError("Unexpected temporary directory")
        work = root / "framework"
        copy_framework(work)
        (work / CASE).write_text(BLOOD.replace("@ROOT@", str(root)), encoding="utf-8")
        result = subprocess.run(
            ["blood", "test", "--frozen", "--engine", "native", CASE],
            check=False, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=600,
        )
        if result.returncode or "executed=1 passed=1 failed=0 skipped=0 refused=0" not in result.stdout:
            raise RuntimeError("Mail fixture failed\n" + result.stdout[-2000:])
        verify((root / "message.eml").read_bytes())
    print("PASS independent MIME parsing, envelope privacy, attachments and Unicode headers")


if __name__ == "__main__":
    main()
