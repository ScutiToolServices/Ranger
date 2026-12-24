import { expect, test } from 'vitest'
import { passwordError } from './password'

test('the password rule of the server', () => {
  for (const good of ['a'.repeat(12), 'a'.repeat(200), 'with a space inside']) expect(passwordError(good), good).toBe('')
  for (const bad of ['', 'a'.repeat(11), 'a'.repeat(201), ' leading space', 'trailing space ', 'accénted letters', 'tab\tinside text']) expect(passwordError(bad), bad).not.toBe('')
})
