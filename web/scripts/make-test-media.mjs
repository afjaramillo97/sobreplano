// Writes the three images the fictitious catalog shows as "developer photos" (SPEC 14, step 9):
// our own vertical gradients in the site's token colors, never kit art nor photos (UI8 license,
// DESIGN.md). Served by `python3 -m http.server 4410` for Playwright and Lighthouse.
// Run: node scripts/make-test-media.mjs. No dependencies: PNG through node:zlib.
//
// Each row is one color, so the files are small, and their shapes differ on purpose: a wide one,
// a tall one (a collage cell crops it) and a plan-like one.

import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { deflateSync } from "node:zlib";

const WEB = join(dirname(fileURLToPath(import.meta.url)), "..");
const OUT = join(WEB, "tests", "fixtures", "media");
const tokens = JSON.parse(readFileSync(join(WEB, "tokens", "sobreplano.tokens.json"), "utf8"));
const color = (path) => path.split(".").reduce((node, key) => node[key], tokens.color.primitive).$value;

const IMAGES = [
  { name: "fachada.png", width: 1200, height: 800, from: color("headline.periwinkle"), to: color("purple.500") },
  { name: "interior.png", width: 800, height: 1200, from: color("headline.violet"), to: color("headline.pink") },
  { name: "planta.png", width: 1000, height: 750, from: color("purple.96"), to: color("purple.90") },
];

const rgb = (hex) => [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16));

const CRC_TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});

function crc32(buffer) {
  let crc = 0xffffffff;
  for (const byte of buffer) crc = CRC_TABLE[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

function chunk(type, data) {
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length);
  const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, crc]);
}

function gradientPng({ width, height, from, to }) {
  const [a, b] = [rgb(from), rgb(to)];
  const rows = [];
  for (let y = 0; y < height; y += 1) {
    const t = y / (height - 1);
    const pixel = a.map((channel, i) => Math.round(channel + (b[i] - channel) * t));
    const row = Buffer.alloc(1 + width * 3); // filter byte 0, then RGB
    for (let x = 0; x < width; x += 1) row.set(pixel, 1 + x * 3);
    rows.push(row);
  }
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header.set([8, 2, 0, 0, 0], 8); // 8-bit RGB, no interlace
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", header),
    chunk("IDAT", deflateSync(Buffer.concat(rows), { level: 9 })),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

mkdirSync(OUT, { recursive: true });
for (const image of IMAGES) {
  const png = gradientPng(image);
  writeFileSync(join(OUT, image.name), png);
  console.log(`${image.name}: ${image.width}×${image.height}, ${(png.length / 1024).toFixed(1)} KB`);
}
