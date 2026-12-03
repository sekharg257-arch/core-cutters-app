/** Lightweight IndexedDB offline cache & inspection note sync queue for field engineers. */

const DB_NAME = "core_cutters_offline_v1";
const DB_VERSION = 1;
const STORE_SNAPSHOT = "fleet_snapshot";
const STORE_NOTES = "inspection_notes";

function openOfflineDb(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === "undefined") return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE_SNAPSHOT)) {
          db.createObjectStore(STORE_SNAPSHOT, { keyPath: "id" });
        }
        if (!db.objectStoreNames.contains(STORE_NOTES)) {
          db.createObjectStore(STORE_NOTES, { keyPath: "id", autoIncrement: true });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

export async function saveFleetSnapshot(snapshot: unknown): Promise<void> {
  const db = await openOfflineDb();
  if (!db) return;
  await new Promise<void>((resolve) => {
    const tx = db.transaction(STORE_SNAPSHOT, "readwrite");
    tx.objectStore(STORE_SNAPSHOT).put({
      id: "latest",
      savedAt: new Date().toISOString(),
      payload: snapshot,
    });
    tx.oncomplete = () => resolve();
    tx.onerror = () => resolve();
  });
  db.close();
}

export async function queueOfflineNote(note: { nodeId: string; text: string }): Promise<void> {
  const db = await openOfflineDb();
  if (!db) return;
  await new Promise<void>((resolve) => {
    const tx = db.transaction(STORE_NOTES, "readwrite");
    tx.objectStore(STORE_NOTES).add({
      ...note,
      createdAt: new Date().toISOString(),
    });
    tx.oncomplete = () => resolve();
    tx.onerror = () => resolve();
  });
  db.close();
}

export async function drainOfflineNotes(
  sender: (note: { nodeId: string; text: string }) => Promise<void>
): Promise<number> {
  const db = await openOfflineDb();
  if (!db) return 0;
  const rows = await new Promise<{ id: number; nodeId: string; text: string }[]>((resolve) => {
    const tx = db.transaction(STORE_NOTES, "readonly");
    const req = tx.objectStore(STORE_NOTES).getAll();
    req.onsuccess = () => resolve((req.result as { id: number; nodeId: string; text: string }[]) || []);
    req.onerror = () => resolve([]);
  });

  let synced = 0;
  for (const row of rows) {
    try {
      await sender({ nodeId: row.nodeId, text: row.text });
      await new Promise<void>((resolve) => {
        const tx = db.transaction(STORE_NOTES, "readwrite");
        tx.objectStore(STORE_NOTES).delete(row.id);
        tx.oncomplete = () => resolve();
        tx.onerror = () => resolve();
      });
      synced += 1;
    } catch {
      break;
    }
  }
  db.close();
  return synced;
}
