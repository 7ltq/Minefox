import json
from pathlib import Path
import tempfile
import unittest
from prepare_runtime import prune_backups


class CleanupTests(unittest.TestCase):
    def test_retains_newest_and_running_packages_and_unrecognized_data(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            items = []
            for index in range(5):
                path = root / f'Minefox.backup-20261213-10000{index}-abcdef'
                path.mkdir(); (path/'minefox-package.json').write_text(json.dumps({'application':'Minefox'}))
                items.append(path)
            (items[1]/'cookies.sqlite').write_bytes(b'protected profile fixture')
            (items[2]/'minefox-package.json').write_text('{"application":"Other"}')
            removed = prune_backups(root, active={items[0]/'Minefox.exe'})
            self.assertEqual(removed, [items[3].name])
            self.assertTrue(all(path.exists() for path in [items[0],items[1],items[2],items[4]]))
    def test_never_removes_current_package_or_unmarked_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve()
            (root/'Minefox').mkdir();(root/'Minefox.backup-personal').mkdir()
            self.assertEqual(prune_backups(root, active=set()), [])
            self.assertTrue((root/'Minefox').is_dir())


if __name__ == '__main__': unittest.main()
