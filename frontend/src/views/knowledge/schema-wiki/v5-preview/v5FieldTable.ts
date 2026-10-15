import type { V5PreviewField } from '../../../../api/schema-wiki/v5/v5PreviewContract.ts'

export interface V5FieldTable {
  readonly caption: string
  readonly columns: readonly string[]
  readonly rows: readonly (readonly string[])[]
  readonly remainder?: string
  readonly preamble?: string
}

function lines(value: string): string[] {
  return value
    .replace(/\r/g, '')
    .split('\n')
    .map(line => line.trim())
    .filter(Boolean)
}

function splitCells(line: string): string[] {
  return line.replace(/(\d)\s+(年交|周岁|岁|万)/g, '$1$2')
    .split(/\s+/).map(cell => cell.trim()).filter(Boolean)
}

function splitMarkdownCells(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '')
  return trimmed.split('|').map(cell => cell.trim().replace(/\\\|/g, '|'))
}

function parseMarkdownTable(value: string): V5FieldTable | null {
  const sourceLines = value.replace(/\r/g, '').split('\n')
  for (let index = 0; index + 2 < sourceLines.length; index += 1) {
    const header = sourceLines[index]?.trim() ?? ''
    const separator = sourceLines[index + 1]?.trim() ?? ''
    if (!header.includes('|') || !_isMarkdownSeparator(separator)) continue
    const columns = splitMarkdownCells(header)
    if (columns.length < 2 || columns.some(column => !column)) continue
    const rows: string[][] = []
    let lastRowIndex = index + 1
    for (let rowIndex = index + 2; rowIndex < sourceLines.length; rowIndex += 1) {
      const line = sourceLines[rowIndex] ?? ''
      if (!line.includes('|') || !line.trim()) break
      const cells = splitMarkdownCells(line)
      if (cells.length !== columns.length) break
      rows.push(cells)
      lastRowIndex = rowIndex
    }
    if (rows.length === 0) continue
    const preceding = sourceLines.slice(0, index)
    const captionIndex = preceding.findLastIndex(line => Boolean(line.trim()))
    return {
      caption: captionIndex >= 0 ? preceding[captionIndex]?.trim() || '原文表格' : '原文表格',
      preamble: preceding.slice(0, Math.max(0, captionIndex)).join('\n').trim(),
      columns,
      rows,
      remainder: sourceLines.slice(lastRowIndex + 1).join('\n').trim(),
    }
  }
  return null
}

function _isMarkdownSeparator(line: string): boolean {
  const cells = splitMarkdownCells(line)
  return cells.length >= 2 && cells.every(cell => /^:?-{3,}:?$/.test(cell))
}

function parseAgeTable(value: string): V5FieldTable | null {
  const rows = lines(value)
    .map(splitCells)
    .filter(cells => cells.length === 5 && /^(?:趸交|\d+年交)$/.test(cells[0] ?? ''))
    .filter(cells => cells.slice(1).every(cell => /^\d+-\d+岁$/.test(cell)))

  if (rows.length === 0) return null
  return {
    caption: '投保年龄条件（按交费年期、被保险人人数和性别）',
    columns: ['交费年期', '单被保险人·男', '单被保险人·女', '双被保险人·男', '双被保险人·女'],
    rows,
  }
}

function parseInvestigationTable(value: string): V5FieldTable | null {
  const rows = lines(value)
    .map(splitCells)
    .filter(cells => cells.length === 4 && /^(?:\d+-\d+周岁|\d+周岁及以上)$/.test(cells[0] ?? ''))

  if (rows.length === 0) return null
  return {
    caption: '累计风险保额触发标准',
    columns: ['年龄', '契调标准（人身险）', '有效财务证明（人身险）', '体检（寿险）'],
    rows,
  }
}

export function parseV5FieldTable(field: V5PreviewField): V5FieldTable | null {
  if (field.state !== 'present' || typeof field.value !== 'string') return null
  const markdownTable = parseMarkdownTable(field.value)
  if (markdownTable) return markdownTable
  if (field.field_id === 'entry_age_range') return parseAgeTable(field.value)
  if (field.field_id === 'underwriting_investigation_requirements') {
    return parseInvestigationTable(field.value)
  }
  return null
}
