// Is the OS folder kept by a cloud service (iCloud, OneDrive, Dropbox, Google Drive), and are
// some of its files only in the cloud? Such a file looks normal, but every read has to download
// it first, which makes the whole OS slow. This only looks and tells. It never moves, downloads
// or changes a file.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const SCAN_MS = 10_000;
const MAX_ENTRIES = 60_000;
const NAMES = { icloud: 'iCloud', onedrive: 'OneDrive', dropbox: 'Dropbox', google: 'Google Drive', other: 'a cloud service' };

function real(target) {
  try { return fs.realpathSync(target); } catch { return path.resolve(target); }
}

function inside(child, parent) {
  const rel = path.relative(parent, child);
  return rel === '' || (rel !== '..' && !rel.startsWith(`..${path.sep}`) && !path.isAbsolute(rel));
}

function providerFromName(name) {
  if (/^icloud/i.test(name)) return 'icloud';
  if (/^onedrive/i.test(name)) return 'onedrive';
  if (/^dropbox/i.test(name)) return 'dropbox';
  if (/^google ?drive/i.test(name)) return 'google';
  return 'other';
}

// macOS marks Desktop and Documents with these names while "Desktop & Documents Folders" is on in iCloud.
function macMarks(folder) {
  const result = spawnSync('/usr/bin/xattr', [folder], { encoding: 'utf8', timeout: 5000, stdio: ['ignore', 'pipe', 'ignore'] });
  return result.status === 0 ? result.stdout : '';
}

// Which cloud service keeps this folder, or null.
export function syncProvider(folder, { home = os.homedir(), platform = process.platform, env = process.env, marks = macMarks } = {}) {
  const target = real(folder);
  const base = real(home);
  if (platform === 'darwin') {
    if (inside(target, path.join(base, 'Library', 'Mobile Documents'))) return 'icloud';
    const cloud = path.join(base, 'Library', 'CloudStorage');
    if (inside(target, cloud) && target !== cloud) return providerFromName(path.relative(cloud, target).split(path.sep)[0]);
    for (const name of ['Documents', 'Desktop']) {
      const top = path.join(base, name);
      if (inside(target, top) && /com\.apple\.(icloud\.desktop|file-provider-domain-id)/.test(marks(top))) return 'icloud';
    }
  }
  if (platform === 'win32') {
    for (const key of ['OneDrive', 'OneDriveConsumer', 'OneDriveCommercial']) {
      if (env[key] && inside(target, real(env[key]))) return 'onedrive';
    }
    if (inside(target, path.join(base, 'iCloudDrive'))) return 'icloud';
  }
  // Dropbox, OneDrive and Google Drive folders that sit straight in the home folder.
  if (inside(target, base) && target !== base) {
    const first = path.relative(base, target).split(path.sep)[0];
    const provider = providerFromName(first);
    if (provider !== 'other' && provider !== 'icloud') return provider;
  }
  return null;
}

// A cloud only file has a size but takes no space on the disk. Small files are skipped,
// because Windows can keep those inside its own index, which looks the same.
export function isCloudOnly(stat) {
  return stat.isFile() && stat.size > 4096 && stat.blocks === 0;
}

export function countCloudOnly(folder, limit = MAX_ENTRIES) {
  const queue = [folder];
  let seen = 0;
  let cloudOnly = 0;
  while (queue.length && seen < limit) {
    const current = queue.pop();
    let entries = [];
    try { entries = fs.readdirSync(current, { withFileTypes: true }); } catch { continue; }
    for (const entry of entries) {
      if (seen >= limit) break;
      seen += 1;
      const full = path.join(current, entry.name);
      if (entry.isSymbolicLink()) continue;
      if (entry.isDirectory()) { queue.push(full); continue; }
      try { if (isCloudOnly(fs.lstatSync(full))) cloudOnly += 1; } catch { /* gone meanwhile */ }
    }
  }
  return { files_checked: seen, cloud_only: cloudOnly, complete: queue.length === 0 && seen < limit };
}

// Listing a cloud only folder can itself wait for a download, so the count runs apart with a time limit.
function scan(folder, timeout) {
  const result = spawnSync(process.execPath, [fileURLToPath(import.meta.url), '--count', folder], {
    encoding: 'utf8', timeout, killSignal: 'SIGKILL', windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'],
  });
  if (result.status === 0) {
    try { return { ...JSON.parse(result.stdout), timed_out: false }; } catch { /* fall through */ }
  }
  return { files_checked: null, cloud_only: null, complete: false, timed_out: true };
}

// The folders the OS reads from: itself, and the tool folders that older installers put outside it.
export function osFolders(root, { home = os.homedir(), env = process.env } = {}) {
  const list = [
    { part: 'os', path: path.resolve(root), hidden: false },
    { part: 'tools', path: path.join(path.dirname(path.resolve(root)), '.ai-verse-tools'), hidden: true },
    { part: 'toolchain', path: env.AI_VERSE_TOOLCHAIN_DIR || path.join(home, '.aiverse'), hidden: true },
  ];
  return list.filter((item) => fs.existsSync(item.path));
}

export function folderReport(root, options = {}) {
  const folders = [];
  for (const item of osFolders(root, options)) {
    const provider = syncProvider(item.path, options);
    // A folder no known service keeps is not scanned: there is nothing that could empty its files.
    folders.push({ ...item, provider, ...(provider && options.count !== false ? scan(item.path, options.timeout ?? SCAN_MS) : {}) });
  }
  const synced = folders.filter((item) => item.provider);
  const slow = synced.filter((item) => item.cloud_only > 0 || item.timed_out);
  return { ok: slow.length === 0, synced: synced.length > 0, slow: slow.length > 0, folders };
}

function oneClick(provider, platform) {
  if (provider === 'icloud') {
    return platform === 'win32'
      ? 'In File Explorer, right click the folder and choose "Always keep on this device".'
      : 'In Finder, right click the folder and choose "Keep Downloaded".';
  }
  if (provider === 'onedrive') return platform === 'darwin' ? 'In Finder, right click the folder and choose "Always Keep on This Device".' : 'In File Explorer, right click the folder and choose "Always keep on this device".';
  if (provider === 'dropbox') return 'Right click the folder, open the Dropbox menu and choose "Make available offline".';
  if (provider === 'google') return 'Right click the folder, open the Google Drive menu and choose "Available offline".';
  return 'In your cloud app, set this folder to stay on this computer.';
}

// Plain words for a member. Empty when there is nothing to say.
export function folderLines(report, { platform = process.platform } = {}) {
  const synced = report.folders.filter((item) => item.provider);
  if (!synced.length) return [];
  const service = NAMES[synced[0].provider];
  const lines = [];
  const missing = synced.reduce((sum, item) => sum + (item.cloud_only || 0), 0);
  if (missing) lines.push(`${missing} of your OS files are only in ${service}, not on this computer. The OS will be very slow until they are downloaded.`);
  else if (synced.some((item) => item.timed_out)) lines.push(`Your OS folder is kept in ${service} and was too slow to check. Some of its files are probably not on this computer.`);
  else lines.push(`Your OS folder is kept in ${service}. ${service} can remove files from this computer to save space, and then the OS becomes very slow.`);
  for (const item of synced) {
    lines.push(`${report.slow ? 'To fix it' : 'To prevent it'}: ${oneClick(item.provider, platform)} Folder: ${item.path}`);
    if (item.hidden && platform === 'darwin') lines.push('That folder is hidden. In Finder press Cmd, Shift and the full stop key together to see it.');
  }
  lines.push('Use this OS folder on one computer at a time. Two computers writing to it through the cloud can damage your saved memory.');
  return lines;
}

// Install and update never fail because of this check.
export function folderWarning(root, options = {}) {
  try {
    const report = folderReport(root, options);
    return { report, lines: folderLines(report, options) };
  } catch {
    return { report: { ok: true, synced: false, slow: false, folders: [], checked: false }, lines: [] };
  }
}

if (process.argv[2] === '--count' && process.argv[3] && process.argv[1] && real(process.argv[1]) === real(fileURLToPath(import.meta.url))) {
  process.stdout.write(JSON.stringify(countCloudOnly(process.argv[3])));
}
