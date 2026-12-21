import type { KeyboardEvent, PointerEvent } from 'react'

export function ResizeHandle({
  width,
  min,
  max,
  panelId,
  onPointerDown,
  onPointerMove,
  onPointerUp,
  onPointerCancel,
  onLostPointerCapture,
  onKeyDown,
}: {
  width: number
  min: number
  max: number
  panelId: string
  onPointerDown: (event: PointerEvent<HTMLDivElement>) => void
  onPointerMove: (event: PointerEvent<HTMLDivElement>) => void
  onPointerUp: (event: PointerEvent<HTMLDivElement>) => void
  onPointerCancel: (event: PointerEvent<HTMLDivElement>) => void
  onLostPointerCapture: (event: PointerEvent<HTMLDivElement>) => void
  onKeyDown: (event: KeyboardEvent<HTMLDivElement>) => void
}) {
  const hintId = `${panelId}-resize-hint`

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize AI search results"
      aria-controls={panelId}
      aria-valuenow={width}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuetext={`${width} pixels`}
      aria-describedby={hintId}
      tabIndex={0}
      className="panel-resize-handle"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerCancel}
      onLostPointerCapture={onLostPointerCapture}
      onKeyDown={onKeyDown}
    >
      <span id={hintId} className="govuk-visually-hidden">
        Press Enter or Space to toggle between minimum and maximum width, or use
        the left and right arrow keys to resize.
      </span>
    </div>
  )
}
