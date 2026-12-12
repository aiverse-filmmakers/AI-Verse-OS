#!/usr/bin/env node
// The cloud folder warning: which service keeps the OS folder, how many files are only in the
// cloud, and the one click that fixes it. A file with a size but no space on disk stands in for a
// cloud only file, which is exactly how macOS and Windows report one.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { countCloudOnly, folderLines, folderReport, folderWarning, isCloudOnly, osFolders, syncProvider } from '../bin/folder-check.mjs';

const temp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'aiv-folder-check-')));
const home = path.join(temp, 'home');
const none = () => '';
const icloudOn = (folder) => (path.basename(folder) === 'Documents' ? 'com.apple.icloud.desktop\ncom.apple.macl\n' : '');
const folder = (...parts) => { const p = path.join(home, ...parts); fs.mkdirSync(p, { recursive: true }); return p; };
// What each platform reports for a cloud only file, without needing a cloud account.
const stat = (size, blocks) => ({ isFile: () => true, size, blocks });

try {
  // 1. Which service keeps the folder.
  const mac = { home, platform: 'darwin', env: {}, marks: none };
  assert.equal(syncProvider(folder('Documents', 'My OS'), mac), null, 'Documents without iCloud is an ordinary folder');
  assert.equal(syncProvider(folder('Documents', 'My OS'), { ...mac, marks: icloudOn }), 'icloud');
  assert.equal(syncProvider(folder('Projects', 'My OS'), { ...mac, marks: icloudOn }), null);
  assert.equal(syncProvider(folder('Library', 'Mobile Documents', 'com~apple~CloudDocs', 'My OS'), mac), 'icloud');
  assert.equal(syncProvider(folder('Library', 'CloudStorage', 'OneDrive-Personal', 'My OS'), mac), 'onedrive');
  assert.equal(syncProvider(folder('Library', 'CloudStorage', 'GoogleDrive-me', 'My Drive', 'My OS'), mac), 'google');
  assert.equal(syncProvider(folder('Dropbox', 'My OS'), mac), 'dropbox');
  const win = { home, platform: 'win32', env: { OneDrive: folder('Cloud One') }, marks: none };
  assert.equal(syncProvider(folder('Cloud One', 'Documents', 'My OS'), win), 'onedrive', 'Windows moves Documents into OneDrive');
  assert.equal(syncProvider(folder('iCloudDrive', 'My OS'), win), 'icloud');
  assert.equal(syncProvider(folder('Documents', 'My OS'), win), null);

  // 2. Cloud only files.
  assert.equal(isCloudOnly(stat(50_000, 0)), true);
  assert.equal(isCloudOnly(stat(50_000, 104)), false);
  assert.equal(isCloudOnly(stat(300, 0)), false, 'tiny files are kept inside the Windows index');
  const root = folder('Documents', 'My OS');
  fs.mkdirSync(path.join(root, '.hidden'), { recursive: true });
  fs.writeFileSync(path.join(root, 'here.md'), 'x'.repeat(9000));
  const holes = process.platform !== 'win32'; // NTFS does not make holes by itself
  for (const name of ['a.md', path.join('.hidden', 'b.md')]) {
    const fd = fs.openSync(path.join(root, name), 'w');
    fs.ftruncateSync(fd, 40_000);
    fs.closeSync(fd);
  }
  const counted = countCloudOnly(root);
  assert.equal(counted.files_checked, 4);
  assert.equal(counted.complete, true);
  if (holes) assert.equal(counted.cloud_only, 2, 'hidden folders are looked at too');
  assert.equal(countCloudOnly(root, 2).complete, false, 'a very large folder stops at its limit');

  // 3. The tools folder an older installer put next to the OS is checked as well.
  fs.mkdirSync(path.join(home, 'Documents', '.ai-verse-tools'), { recursive: true });
  assert.deepEqual(osFolders(root, { home, env: {} }).map((item) => item.part), ['os', 'tools']);

  // 4. What the member reads.
  assert.deepEqual(folderWarning(root, mac).lines, [], 'nothing is said when no cloud service is involved');
  const report = folderReport(root, { ...mac, marks: icloudOn });
  assert.equal(report.synced, true);
  const words = folderLines(report, { platform: 'darwin' }).join('\n');
  assert.match(words, /Keep Downloaded/);
  assert.match(words, /\.ai-verse-tools/);
  assert.match(words, /one computer at a time/);
  if (holes) {
    assert.equal(report.ok, false);
    assert.match(words, /^2 of your OS files are only in iCloud/);
  }
  fs.rmSync(path.join(root, 'a.md'));
  fs.rmSync(path.join(root, '.hidden', 'b.md'));
  const healthy = folderReport(root, { ...mac, marks: icloudOn });
  assert.equal(healthy.ok, true, 'a synced folder with every file present is fine, only worth a word');
  assert.match(folderLines(healthy, { platform: 'darwin' })[0], /can remove files from this computer/);
  const stuck = folderReport(root, { ...mac, marks: icloudOn, timeout: 1 });
  assert.equal(stuck.ok, false);
  assert.match(folderLines(stuck, { platform: 'darwin' })[0], /too slow to check/);
  assert.match(folderLines({ slow: true, folders: [{ path: 'C:\\OS', provider: 'onedrive', cloud_only: 3 }] }, { platform: 'win32' }).join('\n'), /Always keep on this device/);

  // 5. Doctor says it.
  const doctor = spawnSync(process.execPath, [path.resolve('bin/ai-verse-os.mjs'), 'doctor', '--dir', path.resolve('.'), '--json'], { encoding: 'utf8' });
  assert.equal(typeof JSON.parse(doctor.stdout).checks.storage.ok, 'boolean');

  process.stdout.write('cloud folder check: PASS\n');
} finally {
  fs.rmSync(temp, { recursive: true, force: true });
}
