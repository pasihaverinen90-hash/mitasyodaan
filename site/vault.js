// Salatun reseptikirjaston avaaminen selaimessa. Tiedostomuoto: ks. webapp/pages.py.
//   "MSS1" | PBKDF2-kierrokset (uint32, big-endian) | suola (16) | IV (12) | AES-256-GCM-data
// Data on zlib-pakattua JSONia.

const MAGIC = "MSS1";
const KEY_STORAGE = "mss-avain-v1";

function parse(buffer) {
  const bytes = new Uint8Array(buffer);
  if (new TextDecoder().decode(bytes.subarray(0, 4)) !== MAGIC) {
    throw new Error("Tuntematon tiedostomuoto");
  }
  return {
    iterations: new DataView(buffer).getUint32(4),
    salt: bytes.slice(8, 24),
    iv: bytes.slice(24, 36),
    data: bytes.slice(36),
  };
}

async function deriveKey(password, salt, iterations) {
  const material = await crypto.subtle.importKey(
    "raw", new TextEncoder().encode(password.normalize("NFC")), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", hash: "SHA-256", salt, iterations }, material,
    { name: "AES-GCM", length: 256 }, true, ["decrypt"]);
}

async function decryptWithKey(buffer, key) {
  const { iv, data } = parse(buffer);
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, key, data);
  const stream = new Blob([plain]).stream().pipeThrough(new DecompressionStream("deflate"));
  return JSON.parse(await new Response(stream).text());
}

/** Avaa kirjaston salasanalla. Väärä salasana: virhe, jonka name on "OperationError". */
export async function openWithPassword(buffer, password) {
  const { iterations, salt } = parse(buffer);
  const key = await deriveKey(password, salt, iterations);
  return { library: await decryptWithKey(buffer, key), key };
}

const toBase64 = (buffer) => btoa(String.fromCharCode(...new Uint8Array(buffer)));
const fromBase64 = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

/** Tallentaa avaimen (ei salasanaa): pysyvästi tai vain tämän välilehden ajaksi. */
export async function rememberKey(key, persistent) {
  const raw = toBase64(await crypto.subtle.exportKey("raw", key));
  (persistent ? localStorage : sessionStorage).setItem(KEY_STORAGE, raw);
}

/** Avaa kirjaston tallennetulla avaimella. Palauttaa null, jos avainta ei ole tai se ei käy. */
export async function openWithStoredKey(buffer) {
  const stored = localStorage.getItem(KEY_STORAGE) ?? sessionStorage.getItem(KEY_STORAGE);
  if (!stored) return null;
  try {
    const key = await crypto.subtle.importKey("raw", fromBase64(stored), "AES-GCM", false, ["decrypt"]);
    return await decryptWithKey(buffer, key);
  } catch {
    forgetKey(); // salasana on vaihtunut
    return null;
  }
}

export function forgetKey() {
  localStorage.removeItem(KEY_STORAGE);
  sessionStorage.removeItem(KEY_STORAGE);
}
