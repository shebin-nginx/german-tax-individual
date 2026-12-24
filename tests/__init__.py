"""The tests never see the settings and papers of the person at this computer."""
import atexit, os, shutil, tempfile

os.environ["STEUERMAPPE_HOME"] = tempfile.mkdtemp(prefix="steuermappe-test-")
atexit.register(shutil.rmtree, os.environ["STEUERMAPPE_HOME"], True)
