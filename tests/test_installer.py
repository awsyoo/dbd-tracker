import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from dbd_tracker import tracker
from scripts import build_installer, windows_update, release_manifest, update_app
import json


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.payload = b"test installer"
        self.tag = "v9.0.0"
        self.name = build_installer.installer_name(self.tag[1:])
        self.url = f"{windows_update.RELEASES}/{self.tag}/{self.name}"
        self.asset = {"name":self.name, "browser_download_url":self.url,
                      "size":len(self.payload), "digest":"sha256:"+hashlib.sha256(self.payload).hexdigest()}

    def release(self, asset=None, **extra):
        response = Mock(status_code=200)
        response.json.return_value = {"tag_name":self.tag, "assets":[asset or self.asset], **extra}
        return Mock(return_value=response)

    def test_build_only_production_resources(self):
        self.assertEqual(build_installer.app_version(), tracker.VERSION)
        for name in build_installer.ASSETS:
            self.assertTrue((tracker.ROOT/"assets"/name).is_file())
            self.assertNotIn("/",name)

        for name in build_installer.RELEASE_NOTES:
            self.assertTrue((tracker.ROOT/name).is_file())

    def test_frozen_install_never_uses_executable_folder_as_data_home(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"program"
            root.mkdir()
            (root/"config.json").touch()
            with patch.dict("os.environ",{"LOCALAPPDATA":d,"DBD_TRACKER_HOME":""}),patch.object(tracker.sys,"platform","win32"):
                self.assertEqual(tracker.choose_home(root,portable=False),Path(d)/"DBDTracker")
                self.assertEqual(tracker.choose_home(root,portable=True),root)

    def test_only_new_verified_official_release(self):
        release=windows_update.latest_installer("0.9.0",self.release())
        self.assertEqual((release.tag,release.url,release.size),(self.tag,self.url,len(self.payload)))
        self.assertIsNone(windows_update.latest_installer("9.0.0",self.release()))
        self.assertIsNone(windows_update.latest_installer("0.9.0",self.release(prerelease=True)))
        self.assertIsNone(windows_update.latest_installer("0.9.0",self.release({**self.asset,"browser_download_url":"https://example.com/file.exe"})))
        self.assertIsNone(windows_update.latest_installer("0.9.0",self.release(assets=[])))
        with self.assertRaises(ValueError):
            windows_update.latest_installer("0.9.0",self.release({**self.asset,"digest":None}))

    def test_rate_limited_api_uses_official_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/self.name
            path.write_bytes(self.payload)
            manifest=release_manifest.write_manifest(path,self.tag)
            metadata=Mock(status_code=200)
            metadata.json.return_value=json.loads(manifest.read_text())
            redirect=Mock(status_code=302,headers={"Location":update_app.RELEASE_PAGE+"/tag/"+self.tag})
            for code in (403,429):
                get=Mock(side_effect=[Mock(status_code=code),redirect,metadata])
                release=windows_update.latest_installer("0.9.0",get)
                self.assertEqual(release,windows_update.latest_installer("0.9.0",self.release()))
                self.assertEqual(get.call_args.args[0],f"{windows_update.RELEASES}/{self.tag}/update-manifest.json")
            for invalid in (Mock(status_code=404),Mock(status_code=200)):
                if invalid.status_code==200:invalid.json.return_value={"tag_name":self.tag,"assets":[]}
                get=Mock(side_effect=[Mock(status_code=403),redirect,invalid])
                with self.assertRaises(update_app.UpdateRateLimited):
                    windows_update.latest_installer("0.9.0",get)
            get=Mock(side_effect=[Mock(status_code=403),redirect])
            self.assertIsNone(windows_update.latest_installer("9.0.0",get))
            self.assertEqual(get.call_count,2)

    def test_verified_download_and_rollback_on_mismatch(self):
        release=windows_update.latest_installer("0.9.0",self.release())
        response=Mock()
        response.iter_content.return_value=[self.payload]
        context=Mock()
        context.__enter__=Mock(return_value=response)
        context.__exit__=Mock(return_value=False)
        get=Mock(return_value=context)
        with tempfile.TemporaryDirectory() as d:
            path=windows_update.download_installer(release,get,temp_root=d)
            self.assertEqual(path.read_bytes(),self.payload)
            self.assertEqual(path.name,self.name)
        for wrong in (b"tampered",b"x"*100,b"!"*len(self.payload)):
            response.iter_content.return_value=[wrong]
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(ValueError):
                    windows_update.download_installer(release,get,temp_root=d)
                self.assertEqual(list(Path(d).iterdir()),[])


if __name__=="__main__":
    unittest.main()
