"""Run a command. If it fails, the end of its output becomes a note on the GitHub run, readable without a login."""
import subprocess, sys

p, end = subprocess.Popen(sys.argv[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT), b""
for line in p.stdout:
    sys.stdout.buffer.write(line)
    sys.stdout.buffer.flush()
    end = (end + line)[-3500:]
if p.wait():
    print("::error title=" + " ".join(sys.argv[2:4]) + "::" + end.decode("utf8", "replace").replace("%", "%25").replace("\r", "").replace("\n", "%0A"))
sys.exit(1 if p.returncode else 0)
