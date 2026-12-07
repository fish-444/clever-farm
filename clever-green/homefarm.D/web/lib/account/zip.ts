// A minimal ZIP writer: files are stored, not compressed (photos are JPEG already, and the JSON is small).
// shortcut: no ZIP64, so at most 65,535 files and 4 GB in one export; upgrade if an account ever gets that big.

const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

export function crc32(data: Uint8Array): number {
  let c = 0xffffffff;
  for (let i = 0; i < data.length; i++) c = CRC_TABLE[(c ^ data[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

/** Builds a .zip from (name, bytes) pairs. Names are UTF-8 (flag bit 11), all entries get the time `at`. */
export function zipStore(files: { name: string; data: Uint8Array }[], at: Date): Uint8Array<ArrayBuffer> {
  if (files.length > 0xffff) throw new Error("too many files for one zip");
  const enc = new TextEncoder();
  const time = (at.getHours() << 11) | (at.getMinutes() << 5) | (at.getSeconds() >> 1);
  const date = ((at.getFullYear() - 1980) << 9) | ((at.getMonth() + 1) << 5) | at.getDate();
  const parts: Uint8Array[] = [];
  const central: Uint8Array[] = [];
  let offset = 0;
  for (const f of files) {
    const name = enc.encode(f.name);
    const crc = crc32(f.data);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true);
    local.setUint16(4, 20, true); // version needed
    local.setUint16(6, 0x0800, true); // UTF-8 names
    local.setUint16(8, 0, true); // stored
    local.setUint16(10, time, true);
    local.setUint16(12, date, true);
    local.setUint32(14, crc, true);
    local.setUint32(18, f.data.length, true);
    local.setUint32(22, f.data.length, true);
    local.setUint16(26, name.length, true);
    const cd = new DataView(new ArrayBuffer(46));
    cd.setUint32(0, 0x02014b50, true);
    cd.setUint16(4, 20, true);
    cd.setUint16(6, 20, true);
    cd.setUint16(8, 0x0800, true);
    cd.setUint16(12, time, true);
    cd.setUint16(14, date, true);
    cd.setUint32(16, crc, true);
    cd.setUint32(20, f.data.length, true);
    cd.setUint32(24, f.data.length, true);
    cd.setUint16(28, name.length, true);
    cd.setUint32(42, offset, true);
    parts.push(new Uint8Array(local.buffer), name, f.data);
    central.push(new Uint8Array(cd.buffer), name);
    offset += 30 + name.length + f.data.length;
    if (offset > 0xffffffff) throw new Error("zip too large");
  }
  const cdSize = central.reduce((n, p) => n + p.length, 0);
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, files.length, true);
  end.setUint16(10, files.length, true);
  end.setUint32(12, cdSize, true);
  end.setUint32(16, offset, true);
  const all = [...parts, ...central, new Uint8Array(end.buffer)];
  const out = new Uint8Array(all.reduce((n, p) => n + p.length, 0));
  let at2 = 0;
  for (const p of all) {
    out.set(p, at2);
    at2 += p.length;
  }
  return out;
}

/** Reads a zip written by zipStore (stored entries only) through its central directory; checks every CRC. */
export function unzipStore(zip: Uint8Array): Map<string, Uint8Array> {
  const v = new DataView(zip.buffer, zip.byteOffset, zip.byteLength);
  const end = zip.length - 22; // no archive comment in our files
  if (end < 0 || v.getUint32(end, true) !== 0x06054b50) throw new Error("not a zip written by this app");
  const out = new Map<string, Uint8Array>();
  const dec = new TextDecoder();
  let p = v.getUint32(end + 16, true);
  for (let i = 0; i < v.getUint16(end + 10, true); i++) {
    if (p + 46 > zip.length || v.getUint32(p, true) !== 0x02014b50) throw new Error("broken zip");
    if (v.getUint16(p + 10, true) !== 0) throw new Error("compressed entry");
    const size = v.getUint32(p + 20, true);
    const nameLen = v.getUint16(p + 28, true);
    const extraLen = v.getUint16(p + 30, true) + v.getUint16(p + 32, true);
    const name = dec.decode(zip.subarray(p + 46, p + 46 + nameLen));
    const local = v.getUint32(p + 42, true);
    const start = local + 30 + v.getUint16(local + 26, true) + v.getUint16(local + 28, true);
    if (start + size > zip.length) throw new Error("broken zip");
    const data = zip.subarray(start, start + size);
    if (crc32(data) !== v.getUint32(p + 16, true)) throw new Error("damaged file in zip");
    out.set(name, data);
    p += 46 + nameLen + extraLen;
  }
  return out;
}
