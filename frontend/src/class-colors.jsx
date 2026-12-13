import React, {useState} from 'react'

// The first five entries keep the hues of older cards close to their original colors.
const classColors = [
  ['Green', '#D9F8DF'],
  ['Blue', '#D6E8FF'],
  ['Peach', '#FFE8CC'],
  ['Yellow', '#FFCC00'],
  ['Lavender', 'color-mix(in srgb, #D6E8FF, #F3E2FC)'],
  ['Rosewater', 'color-mix(in srgb, #FFE5E3 50%, #F5F5F7)'],
  ['Flamingo', 'color-mix(in srgb, #FFE5E3 80%, #C5221F)'],
  ['Pink', 'color-mix(in srgb, #FFE5E3, #F3E2FC)'],
  ['Mauve', '#F3E2FC'],
  ['Red', '#FF6961'],
  ['Maroon', 'color-mix(in srgb, #790D0D 32%, #FFE5E3)'],
  ['Teal', 'color-mix(in srgb, #D9F8DF, #64A8FF)'],
  ['Sky', 'color-mix(in srgb, #D6E8FF, #34C759 22%)'],
  ['Sapphire', '#64A8FF'],
]

export function classColorStyle(color) {
  return {'--card-color': (classColors[color] ?? classColors[0])[1]}
}

export function ClassColorPicker({initial = 0, previewTitle}) {
  const [selected,setSelected] = useState(initial)
  return <>
    {previewTitle && <div className="class-banner class-color-preview" style={classColorStyle(selected)}>
      <span aria-hidden="true" className="banner-print"/>
      <strong>{previewTitle}</strong>
    </div>}
    <fieldset className="class-color-picker">
      <legend>Card color</legend>
      <div className="class-swatches">{classColors.map(([name],index) => <label key={name}>
        <input type="radio" name="color" value={index} checked={selected === index} onChange={() => setSelected(index)}/>
        <span className="class-swatch" style={classColorStyle(index)}>{name}</span>
      </label>)}</div>
    </fieldset>
  </>
}
