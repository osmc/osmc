import subprocess

subprocess.Popen(["sudo", "-n", "/bin/systemctl", "start", "--no-block", "archery.service"])
