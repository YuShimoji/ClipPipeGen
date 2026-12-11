'use strict';
// Windows legacy video runtime: resolve compatibility junctions before all writes.
const fs = require('node:fs');
const path = require('node:path');
const cp = require('node:child_process');
const { fileURLToPath } = require('node:url');
const { syncBuiltinESMExports } = require('node:module');
const OUTPUT_ROOT = 'D:\\VideoStudio\\output';
const enabled = process.platform === 'win32';
function physical(value) {
  if (value instanceof URL) value = fileURLToPath(value);
  if (Buffer.isBuffer(value)) value = value.toString();
  let current = path.resolve(value), tail = [];
  while (!fs.existsSync(current)) {
    const parent = path.dirname(current);
    if (parent === current) throw new Error(`Cannot resolve output: ${value}`);
    tail.unshift(path.basename(current)); current = parent;
  }
  return path.join(fs.realpathSync.native(current), ...tail);
}
function checkedOutput(value) {
  if (!enabled || typeof value === 'number') return value;
  const resolved = physical(value), root = physical(OUTPUT_ROOT);
  const relative = path.relative(root, resolved);
  if (path.parse(root).root.toLowerCase() !== 'd:\\' || relative === '..' || relative.startsWith('..' + path.sep) || path.isAbsolute(relative)) {
    throw new Error(`Video output must stay on D: ${resolved}; use ${OUTPUT_ROOT}`);
  }
  return value;
}
function writeFlags(flags) {
  return typeof flags === 'number'
    ? Boolean(flags & (fs.constants.O_WRONLY | fs.constants.O_RDWR | fs.constants.O_CREAT | fs.constants.O_TRUNC | fs.constants.O_APPEND))
    : /[wa+]/.test(flags || 'r');
}
function projectKey() {
  const relative = path.relative(path.join(OUTPUT_ROOT,'legacy-workspaces'),physical(__dirname));
  return relative.startsWith('..') || path.isAbsolute(relative) ? path.basename(__dirname) : relative.split(path.sep).join('__');
}
function compatibilityRoot(value) {
  if(!enabled) return path.resolve(value);
  const root = physical(value), relative = path.relative(path.join(OUTPUT_ROOT,'legacy-workspaces'),root);
  if(relative.startsWith('..') || path.isAbsolute(relative)) return root;
  const parts = relative.split(path.sep);
  let base = 'C:\\Users\\thank\\Storage\\Media Contents Projects';
  if(parts[0]==='cloud') {parts.shift();base=path.join(base,'.codex-cloud-20261011');}
  else if(parts[0]==='synced') {parts.shift();base='C:\\Users\\thank\\Documents\\Codex\\2026-10-02\\task\\synced-checkouts';}
  const alias = path.join(base,...parts);
  return fs.existsSync(alias) && physical(alias).toLowerCase()===root.toLowerCase() ? alias : root;
}
function compatibilityPath(value) {
  if(!enabled) return value;
  const root = physical(__dirname), alias = compatibilityRoot(root);
  const resolved = path.resolve(value), relative = path.relative(root,resolved);
  if(alias!==root && relative!=='..' && !relative.startsWith('..'+path.sep) && !path.isAbsolute(relative)) {
    return path.join(alias,relative);
  }
  return value;
}
function checkChild(executable, args) {
  if (!Array.isArray(args)) return;
  const outputs = new Set(['-o','--output','--output-dir','--output-root','--out','--root','--work-dir','--cache-dir','--report','--receipt']);
  args.forEach((arg, i) => {
    const split = String(arg).indexOf('='), key = split < 0 ? arg : arg.slice(0,split);
    if (outputs.has(key)) {
      const value = split < 0 ? args[i+1] : arg.slice(split+1);
      if (value && value !== '-') checkedOutput(value);
    }
  });
  if (path.parse(executable).name.toLowerCase() === 'ffmpeg') {
    const value = args.at(-1);
    if (value && value !== '-' && !value.startsWith('pipe:') && !value.startsWith('-')) checkedOutput(value);
  }
}
function configureElectron(app,dialog) {
  if (!enabled || app.__videoDStorageConfigured) return;
  app.__videoDStorageConfigured = true;
  const base = path.join(OUTPUT_ROOT, 'legacy-runtime', projectKey(), 'electron');
  fs.mkdirSync(base, {recursive:true});
  // Existing userData is migrated separately and verified before this is enabled.
  for (const key of ['userData','logs','crashDumps']) {
    const target = path.join(base,key); fs.mkdirSync(target,{recursive:true}); app.setPath(key,target);
  }
  app.setPath('sessionData',path.join(base,'userData'));
  app.setPath('temp', process.env.TEMP);
  const exports = path.join(OUTPUT_ROOT,'legacy-runtime',projectKey(),'exports');
  fs.mkdirSync(exports,{recursive:true});
  app.setPath('downloads',exports);
  if(dialog) {
    const showSave = dialog.showSaveDialog.bind(dialog);
    dialog.showSaveDialog = async (...args) => {
      const index = args.length-1, options = {...args[index]};
      try { if(!options.defaultPath || !path.isAbsolute(options.defaultPath)) throw new Error('default'); checkedOutput(options.defaultPath); }
      catch { options.defaultPath = path.join(exports,path.basename(options.defaultPath || 'output.json')); }
      args[index] = options;
      const result = await showSave(...args);
      if(!result.canceled) checkedOutput(result.filePath);
      return result;
    };
  }
  const original = app.setPath.bind(app);
  app.setPath = (name,value) => { checkedOutput(value); return original(name,value); };
}
if (enabled) {
  const runtime = path.join(OUTPUT_ROOT,'legacy-runtime',projectKey());
  const temporary = path.join(runtime,'temp'); checkedOutput(temporary); fs.mkdirSync(temporary,{recursive:true});
  for (const key of ['TEMP','TMP','TMPDIR']) process.env[key] = temporary;
  for (const [key, child] of Object.entries({UV_CACHE_DIR:'uv',PIP_CACHE_DIR:'pip',HF_HOME:'huggingface',HF_HUB_CACHE:'huggingface/hub',TORCH_HOME:'torch',XDG_CACHE_HOME:'xdg',npm_config_cache:'npm'})) {
    process.env[key] = path.join(runtime,'cache',child);
  }
  process.env.PYTHONDONTWRITEBYTECODE = '1';
  for (const target of [fs,fs.promises]) {
    for (const name of ['writeFile','appendFile','mkdir','mkdtemp','rm','rmdir','unlink','truncate','chmod','utimes']) {
      for (const suffix of ['', 'Sync']) {
        const key = name+suffix, original = target[key]; if (!original) continue;
        target[key] = function(...args) { checkedOutput(args[0]); return original.apply(this,args); };
      }
    }
    for (const name of ['copyFile','cp','rename','link','symlink']) {
      for (const suffix of ['', 'Sync']) {
        const key = name+suffix, original = target[key]; if (!original) continue;
        target[key] = function(...args) {
          checkedOutput(args[1]); if (name === 'rename') checkedOutput(args[0]);
          return original.apply(this,args);
        };
      }
    }
    for (const key of ['open','openSync']) {
      const original = target[key]; if (!original) continue;
      target[key] = function(...args) { if(writeFlags(args[1])) checkedOutput(args[0]); return original.apply(this,args); };
    }
  }
  const stream = fs.createWriteStream;
  fs.createWriteStream = function(...args) { checkedOutput(args[0]); return stream.apply(this,args); };
  for (const key of ['spawn','spawnSync','execFile','execFileSync']) {
    const original = cp[key]; cp[key] = function(...args) { checkChild(args[0],args[1]); return original.apply(this,args); };
  }
  syncBuiltinESMExports();
}
module.exports = {checkedOutput,configureElectron,checkChild,canonicalPath:physical,compatibilityRoot,compatibilityPath};
