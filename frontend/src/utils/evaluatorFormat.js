export function formatDate(iso, fallback = "—") {
  if (!iso) return fallback;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return fallback;
  return date.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatDateTime(iso, fallback = "—") {
  if (!iso) return fallback;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return fallback;
  return date.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

export function getErrorMessage(error, fallback = "Something went wrong. Please try again.") {
  return error?.message || fallback;
}

export function compareValues(a, b) {
  if (a == null && b == null) return 0;
  if (a == null) return 1;
  if (b == null) return -1;
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b), undefined, { sensitivity: "base", numeric: true });
}

function toDisplayText(item) {
  if (item == null) return "";
  if (typeof item === "string") return item.trim();
  if (typeof item === "number" || typeof item === "boolean") return String(item);
  if (typeof item === "object") {
    const candidate = item.label || item.name || item.text || item.title || item.value;
    if (candidate != null && typeof candidate !== "object") {
      return String(candidate).trim();
    }
  }
  return "";
}

/**
 * Safely normalize `project.objectives` regardless of backend format:
 * - Array -> `{ kind: "list", items: string[] }`
 * - JSON string containing an array -> `{ kind: "list", items: string[] }`
 * - Plain non-empty string -> `{ kind: "text", text: string }`
 * - Null / undefined / empty -> `{ kind: "empty", text: "Not provided." }`
 * - Unexpected object -> `{ kind: "text", text: ... }` or `{ kind: "empty", text: "Not provided." }`
 */
export function normalizeObjectives(value) {
  if (Array.isArray(value)) {
    const items = value.map(toDisplayText).filter(Boolean);
    return items.length > 0
      ? { kind: "list", items }
      : { kind: "empty", text: "Not provided." };
  }
  if (typeof value === "string") {
    const trimmed = value.trim();
    if (!trimmed) return { kind: "empty", text: "Not provided." };
    if (trimmed.startsWith("[")) {
      try {
        const parsed = JSON.parse(trimmed);
        if (Array.isArray(parsed)) {
          const items = parsed.map(toDisplayText).filter(Boolean);
          return items.length > 0
            ? { kind: "list", items }
            : { kind: "empty", text: "Not provided." };
        }
      } catch {
        // Not valid JSON array — render as plain readable text.
      }
    }
    return { kind: "text", text: trimmed };
  }
  if (value && typeof value === "object") {
    const text = toDisplayText(value);
    if (text) return { kind: "text", text };
    const values = Object.values(value).map(toDisplayText).filter(Boolean);
    if (values.length > 0) return { kind: "list", items: values };
  }
  return { kind: "empty", text: "Not provided." };
}

/**
 * Safely normalize list-like project fields (`techStack`, `modelsAndTools`).
 * Always returns `string[]` so `.map()` can never crash.
 */
export function normalizeStringList(value) {
  if (Array.isArray(value)) {
    return value.map(toDisplayText).filter(Boolean);
  }
  if (typeof value === "string") {
    const trimmed = value.trim();
    if (!trimmed) return [];
    if (trimmed.startsWith("[")) {
      try {
        const parsed = JSON.parse(trimmed);
        if (Array.isArray(parsed)) {
          return parsed.map(toDisplayText).filter(Boolean);
        }
      } catch {
        // Fall through to comma-separated parsing.
      }
    }
    return trimmed
      .split(",")
      .map((part) => part.trim())
      .filter(Boolean);
  }
  if (value && typeof value === "object") {
    const text = toDisplayText(value);
    if (text) return [text];
    return Object.values(value).map(toDisplayText).filter(Boolean);
  }
  return [];
}
