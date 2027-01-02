"""Check both installer manifests without running an installer or starting the app."""
import re
import unittest
from pathlib import Path

import install_macos
import mcp_server


ROOT = Path(__file__).resolve().parents[1]


class Packaging(unittest.TestCase):
    def test_installer_parity(self):
        windows = (ROOT/'Install-Ecut.ps1').read_text('utf-8-sig')
        manifest = windows.split('$files = @(', 1)[1].split(')', 1)[0]
        win_files = [s.replace('\\','/') for s in re.findall(r"'([^']+)'", manifest)]
        self.assertCountEqual(win_files, install_macos.FILES)
        for filename in win_files:
            with self.subTest(filename=filename):
                self.assertTrue((ROOT/filename).is_file())
                self.assertNotIn(Path(filename).suffix.lower(), {'.onnx','.dll','.exe','.pth'})
                self.assertNotIn('本地项目',Path(filename).parts)

    def test_ui_assets(self):
        html = (ROOT/'web/index.html').read_text('utf-8')
        editor = (ROOT/'editor.py').read_text('utf-8')
        assets = set(re.findall(r'(?:src|href)="(/[^"?]+)', html))
        self.assertTrue({'/audio_ranges.js','/audio_ranges.css','/app.js'} <= assets)
        for url in assets:
            with self.subTest(url=url):
                self.assertIn('web'+url, install_macos.FILES)
                self.assertIn(url,editor)

    def test_tool_schema_and_version(self):
        info = mcp_server.handle({'id':1,'method':'initialize'})['result']['serverInfo']
        version = '.'.join(info['version'].split('.')[:2])
        self.assertIn('Ecut '+version, (ROOT/'README.md').read_text('utf-8').splitlines()[0])
        schema = mcp_server.operation['properties']
        self.assertIn('delete_audio_range', schema['op']['enum'])
        self.assertCountEqual(schema['track']['enum'], ['sound','separated'])


if __name__ == '__main__':
    unittest.main()
