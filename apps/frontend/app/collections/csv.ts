
// Prevent spreadsheet formula execution,
// including leading whitespace/control characters.

export function csvCell(value: string): string {
  const safe =
    /^[\s\u0000-\u001f]*[=+\-@]|^[\t\r\n]/.test(value)
      ? `'${value}`
      : value;

  return `"${safe.replace(/"/g, '""')}"`;
}
