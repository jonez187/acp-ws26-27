import type { Ref } from 'react'

export type Choice<T extends string | number> = {
  value: T
  label: string
  description?: string
}

type Props<T extends string | number> = {
  name: string
  legend: string
  hint?: string
  variant: 'pills' | 'cards' | 'squares'
  choices: readonly Choice<T>[]
  value: T | undefined
  onChange: (value: T) => void
  error?: string
  /** Verweis auf die erste Option, um bei Fehlern dorthin zu springen. */
  firstInputRef?: Ref<HTMLInputElement>
}

/** Auswahl genau einer Option, umgesetzt mit nativen Radio-Buttons. */
function ChoiceGroup<T extends string | number>(props: Props<T>) {
  const { name, legend, hint, variant, choices, value, onChange, error, firstInputRef } = props
  const hintId = `${name}-hint`
  const errorId = `${name}-error`
  const describedBy = [hint && hintId, error && errorId].filter(Boolean).join(' ')

  return (
    <fieldset className="choice-group" aria-describedby={describedBy || undefined}>
      <legend>{legend}</legend>
      {hint && (
        <p className="hint" id={hintId}>
          {hint}
        </p>
      )}
      <div className={`choices ${variant}${error ? ' invalid' : ''}`}>
        {choices.map((choice, index) => (
          <label key={choice.value} className="choice">
            <input
              ref={index === 0 ? firstInputRef : undefined}
              type="radio"
              name={name}
              value={choice.value}
              checked={choice.value === value}
              onChange={() => onChange(choice.value)}
            />
            <span className="choice-label">{choice.label}</span>
            {choice.description && (
              <span className="choice-description">{choice.description}</span>
            )}
          </label>
        ))}
      </div>
      {error && (
        <p className="error" id={errorId}>
          {error}
        </p>
      )}
    </fieldset>
  )
}

export default ChoiceGroup
