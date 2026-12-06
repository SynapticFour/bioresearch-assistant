/** Ferrum returns a JSON array. Some clients wrap the same rows in `objects`. */
export function drsObjectList<T>(data: unknown): T[] {
  if (Array.isArray(data)) return data as T[];
  if (data && typeof data === "object") {
    const record = data as { objects?: unknown; drs_objects?: unknown };
    if (Array.isArray(record.objects)) return record.objects as T[];
    if (Array.isArray(record.drs_objects)) return record.drs_objects as T[];
  }
  return [];
}
