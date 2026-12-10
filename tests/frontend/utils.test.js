import { describe, expect, it } from 'vitest'
import { maskPhone, formatDuration } from '../../frontend/src/utils/format.js'
import { extractVariables, renderPreview, templateProblems } from '../../frontend/src/utils/template.js'

describe('maskPhone', () => {
  it('keeps only the last four digits', () => expect(maskPhone('+919876543210')).toBe('+••••••••3210'))
  it('handles empty input', () => expect(maskPhone('')).toBe(''))
})

describe('formatDuration', () => {
  it('formats seconds, minutes and hours', () => {
    expect(formatDuration(45)).toBe('45s')
    expect(formatDuration(125)).toBe('2m 5s')
    expect(formatDuration(3700)).toBe('1h 1m')
    expect(formatDuration(null)).toBe('—')
  })
})

describe('template helpers', () => {
  it('extracts unique variables', () => expect(extractVariables('{{name}} {{ phone }} {{name}}')).toEqual(['name', 'phone']))
  it('renders and reports unresolved values', () => {
    const r = renderPreview('Hi {{name}} at {{phone}} {{nope}}', { name: 'Asha', phone: '' })
    expect(r.text).toBe('Hi Asha at {{phone}} {{nope}}')
    expect(r.empty).toEqual(['phone'])
    expect(r.unknown).toEqual(['nope'])
  })
  it('flags problems', () => {
    expect(templateProblems('Hello {{name}}')).toEqual([])
    expect(templateProblems('')).toContain('Template is empty')
    expect(templateProblems('{{bad}}')[0]).toMatch(/Unknown variables/)
    expect(templateProblems('Hi {{name')[0]).toMatch(/Malformed/)
  })
})
