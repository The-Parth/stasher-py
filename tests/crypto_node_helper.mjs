// Helper script for cross-compatibility testing between WebCrypto (Node.js) and Python stasher.crypto
import { webcrypto } from 'node:crypto';
const crypto = webcrypto;

const PBKDF2_ITERATIONS = 250_000;
const KEY_LENGTH = 256;
const SALT_LENGTH = 16;
const IV_LENGTH = 12;

function bufToB64(buf) {
  return Buffer.from(buf).toString('base64');
}

function b64ToBuf(b64) {
  return Buffer.from(b64, 'base64');
}

async function deriveKeyGCM(password, salt) {
  const encoder = new TextEncoder();
  const baseKey = await crypto.subtle.importKey('raw', encoder.encode(password), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey(
    { name: 'PBKDF2', salt, iterations: PBKDF2_ITERATIONS, hash: 'SHA-256' },
    baseKey,
    { name: 'AES-GCM', length: KEY_LENGTH },
    false, ['encrypt', 'decrypt']
  );
}

async function deriveKeyKW(password, salt) {
  const encoder = new TextEncoder();
  const baseKey = await crypto.subtle.importKey('raw', encoder.encode(password), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey(
    { name: 'PBKDF2', salt, iterations: PBKDF2_ITERATIONS, hash: 'SHA-256' },
    baseKey,
    { name: 'AES-KW', length: KEY_LENGTH },
    false, ['wrapKey', 'unwrapKey']
  );
}

async function generateEditTokenV3(password, stashId, salt) {
  const encoder = new TextEncoder();
  const baseKey = await crypto.subtle.importKey('raw', encoder.encode(password + stashId), 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits(
    { name: 'PBKDF2', salt, iterations: PBKDF2_ITERATIONS, hash: 'SHA-256' },
    baseKey,
    256
  );
  return bufToB64(bits);
}

async function hashEditToken(tokenB64, saltB64) {
  const token = b64ToBuf(tokenB64);
  const salt = b64ToBuf(saltB64);
  const combined = new Uint8Array(token.length + salt.length);
  combined.set(token, 0);
  combined.set(salt, token.length);
  const hashBuf = await crypto.subtle.digest('SHA-256', combined);
  return bufToB64(hashBuf);
}

async function wrapMasterKey(masterKey, password) {
  const salt = crypto.getRandomValues(new Uint8Array(SALT_LENGTH));
  const kw = await deriveKeyKW(password, salt);
  const wrapped = await crypto.subtle.wrapKey('raw', masterKey, kw, 'AES-KW');
  return { salt: bufToB64(salt), wrappedKey: bufToB64(wrapped) };
}

async function unwrapMasterKey(wrappedKeyB64, password, saltB64) {
  const salt = b64ToBuf(saltB64);
  const wrappedKeyBuf = b64ToBuf(wrappedKeyB64);
  const kw = await deriveKeyKW(password, salt);
  return crypto.subtle.unwrapKey('raw', wrappedKeyBuf, kw, 'AES-KW', { name: 'AES-GCM', length: KEY_LENGTH }, true, ['encrypt', 'decrypt']);
}

async function encryptV3(data, stashId, adminPassword, readPassword) {
  const encoder = new TextEncoder();
  const plaintext = encoder.encode(JSON.stringify(data));
  const iv = crypto.getRandomValues(new Uint8Array(IV_LENGTH));
  const masterKey = await crypto.subtle.generateKey({ name: 'AES-GCM', length: KEY_LENGTH }, true, ['encrypt', 'decrypt']);
  const ciphertextBuf = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, masterKey, plaintext);
  const { salt: masterSalt, wrappedKey: masterWrappedKey } = await wrapMasterKey(masterKey, adminPassword);

  let readSalt, readWrappedKey;
  if (readPassword) {
    const wrapped = await wrapMasterKey(masterKey, readPassword);
    readSalt = wrapped.salt;
    readWrappedKey = wrapped.wrappedKey;
  }

  const authTokenSaltArray = crypto.getRandomValues(new Uint8Array(SALT_LENGTH));
  const editToken = await generateEditTokenV3(adminPassword, stashId, authTokenSaltArray);
  const authTokenSalt = bufToB64(authTokenSaltArray);
  const authTokenVerifier = await hashEditToken(editToken, authTokenSalt);

  return {
    payload: {
      schemaVersion: 3,
      stashId,
      iv: bufToB64(iv),
      ciphertext: bufToB64(ciphertextBuf),
      masterSalt,
      masterWrappedKey,
      authTokenSalt,
      authTokenVerifier,
      ...(readSalt && readWrappedKey ? { readSalt, readWrappedKey } : {})
    },
    editToken
  };
}

async function decryptV3(payload, password) {
  let masterKey;
  let role = 'admin';
  try {
    masterKey = await unwrapMasterKey(payload.masterWrappedKey, password, payload.masterSalt);
  } catch (err) {
    if (payload.readWrappedKey && payload.readSalt) {
      masterKey = await unwrapMasterKey(payload.readWrappedKey, password, payload.readSalt);
      role = 'read';
    } else {
      throw err;
    }
  }

  const iv = b64ToBuf(payload.iv);
  const ciphertext = b64ToBuf(payload.ciphertext);
  const plaintextBuf = await crypto.subtle.decrypt({ name: 'AES-GCM', iv }, masterKey, ciphertext);
  const decoder = new TextDecoder();
  const data = JSON.parse(decoder.decode(plaintextBuf));
  return { data, role };
}

const command = process.argv[2];

if (command === 'encrypt') {
  const stashId = process.argv[3];
  const adminPassword = process.argv[4];
  const readPassword = process.argv[5];
  const data = JSON.parse(process.argv[6]);
  const result = await encryptV3(data, stashId, adminPassword, readPassword);
  console.log(JSON.stringify(result));
} else if (command === 'decrypt') {
  const password = process.argv[3];
  const payload = JSON.parse(process.argv[4]);
  const result = await decryptV3(payload, password);
  console.log(JSON.stringify(result));
}
