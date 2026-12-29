
// Prevent spreadsheet formula execution,
// including leading whitespace/control characters.

export function csvCell(value: string): string {
  const safe =
    /^[\s\u0000-\u001f]*[=+\-@]|^[\t\r\n]/.test(value)
      ? `'${value}`
      : value;

  return `"${safe.replace(/"/g, '""')}"`;
}

/** UTF-8 spreadsheet-safe CSV, preserving commas, newlines and quotes. */
export function csvFile(rows: string[][]): string {
  return '\uFEFF' + rows.map(row => row.map(csvCell).join(',')).join('\r\n') + '\r\n';
}
