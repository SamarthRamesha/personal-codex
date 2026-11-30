import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest


class InstallerInputTests(unittest.TestCase):
    def setUp(self):
        path=Path(__file__).resolve().parents[1]/'scripts/install_jarvis_service.py'
        spec=importlib.util.spec_from_file_location('reviewed_installer',path)
        self.installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.installer)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.source=self.root/'source';self.source.write_bytes(b'Verified synthetic input')

    def test_only_verified_input_is_copied(self):
        digest=hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.installer.copy_verified(self.source,self.root/'copied',digest,100)
        self.assertEqual((self.root/'copied').read_bytes(),self.source.read_bytes())

    def test_wrong_hash_and_oversized_input_leave_no_destination(self):
        for digest,maximum in (('0'*64,100),('0'*64,1)):
            with self.assertRaises(ValueError):self.installer.copy_verified(self.source,self.root/'bad',digest,maximum)
            self.assertFalse((self.root/'bad').exists())

    def test_symlink_input_and_existing_destination_are_refused(self):
        link=self.root/'link';link.symlink_to(self.source)
        with self.assertRaises(OSError):self.installer.read_regular(link,100)
        digest=hashlib.sha256(self.source.read_bytes()).hexdigest()
        with self.assertRaises(FileExistsError):self.installer.copy_verified(self.source,self.source,digest,100)
