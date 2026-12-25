// A small formatted Excel file, because CSV cannot store widths or wrapping.
// An .xlsx file is a ZIP of XML files. Entries are stored uncompressed.

const MAX_CELL = 32767; // Excel's limit for one cell.

function escapeXml(value: string): string {
  return value
    // Characters that XML does not allow.
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g, '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

// Text cells are never run as formulas.
function cellXml(value: string, style: number): string {
  if (!value) return `<c s="${style}"/>`;

  if (/^(0|[1-9]\d{0,14})$/.test(value)) {
    return `<c s="${style}"><v>${value}</v></c>`;
  }

  const text = escapeXml(value.slice(0, MAX_CELL));
  return `<c s="${style}" t="inlineStr"><is><t xml:space="preserve">${text}</t></is></c>`;
}

function sheetXml(rows: string[][]): string {
  const columns = (rows[0] ?? [])
    .map((_, index) => {
      const longest = Math.max(
        ...rows.map((row) => (row[index] ?? '').length)
      );
      const width = Math.min(60, Math.max(12, longest + 3));
      return `<col min="${index + 1}" max="${index + 1}" width="${width}" customWidth="1"/>`;
    })
    .join('');

  const body = rows
    .map(
      (row, index) =>
        `<row>${row.map((value) => cellXml(value, index ? 2 : 1)).join('')}</row>`
    )
    .join('');

  return (
    `<worksheet xmlns="${MAIN}"><sheetViews><sheetView workbookViewId="0">` +
    '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>' +
    `</sheetView></sheetViews><cols>${columns}</cols><sheetData>${body}</sheetData></worksheet>`
  );
}

const MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
const RELS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
const PACKAGE = 'http://schemas.openxmlformats.org/package/2006';
const TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml';

const border =
  '<border><left/><right/><top/><bottom/><diagonal/></border>' +
  `<border>${['left', 'right', 'top', 'bottom']
    .map((side) => `<${side} style="thin"><color rgb="FFD5DFE9"/></${side}>`)
    .join('')}<diagonal/></border>`;

// Cell styles: 0 default, 1 header, 2 body.
const styles =
  `<styleSheet xmlns="${MAIN}">` +
  '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>' +
  '<font><b/><sz val="11"/><color rgb="FF29445F"/><name val="Calibri"/></font></fonts>' +
  '<fills count="3"><fill><patternFill patternType="none"/></fill>' +
  '<fill><patternFill patternType="gray125"/></fill>' +
  '<fill><patternFill patternType="solid"><fgColor rgb="FFE8EEF5"/></patternFill></fill></fills>' +
  `<borders count="2">${border}</borders>` +
  '<cellStyleXfs count="1"><xf/></cellStyleXfs>' +
  '<cellXfs count="3"><xf xfId="0"/>' +
  '<xf xfId="0" fontId="1" fillId="2" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>' +
  '<xf xfId="0" borderId="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="top" wrapText="1"/></xf>' +
  '</cellXfs></styleSheet>';

function crc32(data: Uint8Array): number {
  let crc = 0xffffffff;
  for (const byte of data) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit += 1) {
      crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
    }
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function zip(files: Record<string, string>) {
  const encoder = new TextEncoder();
  const parts: Uint8Array[] = [];
  const directory: Uint8Array[] = [];
  let offset = 0;

  // Little-endian numbers, given as [value, byte count].
  const bytes = (...fields: [number, number][]) =>
    Uint8Array.from(
      fields.flatMap(([value, size]) =>
        Array.from({ length: size }, (_, i) => (value >>> (8 * i)) & 255)
      )
    );

  for (const [path, text] of Object.entries(files)) {
    const name = encoder.encode(path);
    const data = encoder.encode(
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n${text}`
    );
    // Version, flags, method (stored), time, date (1980-01-01), checksum,
    // sizes, name length, extra length.
    const shared: [number, number][] = [
      [20, 2], [0, 2], [0, 2], [0, 2], [33, 2], [crc32(data), 4],
      [data.length, 4], [data.length, 4], [name.length, 2], [0, 2],
    ];

    parts.push(bytes([0x04034b50, 4], ...shared), name, data);
    directory.push(
      bytes(
        [0x02014b50, 4], [20, 2], ...shared,
        [0, 2], [0, 2], [0, 2], [0, 4], [offset, 4]
      ),
      name
    );
    offset += 30 + name.length + data.length;
  }

  const count = Object.keys(files).length;
  const directorySize = directory.reduce((sum, part) => sum + part.length, 0);
  const all = [
    ...parts,
    ...directory,
    bytes(
      [0x06054b50, 4], [0, 2], [0, 2], [count, 2], [count, 2],
      [directorySize, 4], [offset, 4], [0, 2]
    ),
  ];

  const result = new Uint8Array(all.reduce((sum, part) => sum + part.length, 0));
  let position = 0;
  for (const part of all) {
    result.set(part, position);
    position += part.length;
  }
  return result;
}

/** The first row is the header. */
export function xlsxFile(rows: string[][]) {
  return zip({
    '[Content_Types].xml':
      `<Types xmlns="${PACKAGE}/content-types">` +
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
      `<Override PartName="/xl/workbook.xml" ContentType="${TYPE}.sheet.main+xml"/>` +
      `<Override PartName="/xl/worksheets/sheet1.xml" ContentType="${TYPE}.worksheet+xml"/>` +
      `<Override PartName="/xl/styles.xml" ContentType="${TYPE}.styles+xml"/></Types>`,
    '_rels/.rels':
      `<Relationships xmlns="${PACKAGE}/relationships">` +
      `<Relationship Id="rId1" Type="${RELS}/officeDocument" Target="xl/workbook.xml"/></Relationships>`,
    'xl/workbook.xml':
      `<workbook xmlns="${MAIN}" xmlns:r="${RELS}"><sheets>` +
      '<sheet name="Comparison" sheetId="1" r:id="rId1"/></sheets></workbook>',
    'xl/_rels/workbook.xml.rels':
      `<Relationships xmlns="${PACKAGE}/relationships">` +
      `<Relationship Id="rId1" Type="${RELS}/worksheet" Target="worksheets/sheet1.xml"/>` +
      `<Relationship Id="rId2" Type="${RELS}/styles" Target="styles.xml"/></Relationships>`,
    'xl/styles.xml': styles,
    'xl/worksheets/sheet1.xml': sheetXml(rows),
  });
}
