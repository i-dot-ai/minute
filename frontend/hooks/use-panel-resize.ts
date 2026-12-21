import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent,
} from 'react'

const DEFAULT_WIDTH = 320
const RESIZE_STEP = 16
const DRAG_THRESHOLD = 5

const clamp = (value: number, min: number, max: number) =>
  Math.min(Math.max(value, min), max)

export function usePanelResize() {
  const [containerWidth, setContainerWidth] = useState(0)
  const [widthSetting, setWidthSetting] = useState<number | 'max'>(
    DEFAULT_WIDTH
  )
  const observerRef = useRef<ResizeObserver | null>(null)
  const dragState = useRef<{
    pointerId: number
    startX: number
    startWidth: number
    moved: boolean
  } | null>(null)

  const containerRef = useCallback((node: HTMLDivElement | null) => {
    observerRef.current?.disconnect()
    observerRef.current = null
    if (!node) return

    const updateWidth = () =>
      setContainerWidth(node.getBoundingClientRect().width)
    updateWidth()

    if (typeof ResizeObserver === 'undefined') return
    observerRef.current = new ResizeObserver(updateWidth)
    observerRef.current.observe(node)
  }, [])

  useEffect(
    () => () => {
      document.body.style.userSelect = ''
      document.body.style.cursor = ''
    },
    []
  )

  const maxWidth = Math.round(
    containerWidth > 0 ? containerWidth / 2 : DEFAULT_WIDTH
  )
  const minWidth = Math.min(DEFAULT_WIDTH, maxWidth)
  const width =
    widthSetting === 'max'
      ? maxWidth
      : Math.round(clamp(widthSetting, minWidth, maxWidth))

  const setFreeWidth = (nextWidth: number) => {
    setWidthSetting(clamp(nextWidth, minWidth, maxWidth))
  }

  const toggleWidth = () => {
    if (minWidth >= maxWidth) return
    setWidthSetting(width <= (minWidth + maxWidth) / 2 ? 'max' : minWidth)
  }

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    switch (event.key) {
      case 'ArrowLeft':
        // The panel is on the right, so moving the separator left widens it
        event.preventDefault()
        setFreeWidth(width + RESIZE_STEP)
        break
      case 'ArrowRight':
        event.preventDefault()
        setFreeWidth(width - RESIZE_STEP)
        break
      case 'Home':
        event.preventDefault()
        setWidthSetting(minWidth)
        break
      case 'End':
        event.preventDefault()
        setWidthSetting('max')
        break
      case 'Enter':
      case ' ':
        event.preventDefault()
        toggleWidth()
        break
    }
  }

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (event.pointerType === 'mouse' && event.button !== 0) return
    event.currentTarget.focus()
    event.currentTarget.setPointerCapture(event.pointerId)
    dragState.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startWidth: width,
      moved: false,
    }
    document.body.style.userSelect = 'none'
    document.body.style.cursor = 'col-resize'
  }

  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const drag = dragState.current
    if (!drag || drag.pointerId !== event.pointerId) return
    const deltaX = event.clientX - drag.startX
    if (!drag.moved) {
      if (Math.abs(deltaX) < DRAG_THRESHOLD) return
      drag.moved = true
    }
    setFreeWidth(drag.startWidth - deltaX)
  }

  const endDrag = (event: PointerEvent<HTMLDivElement>, cancelled: boolean) => {
    const drag = dragState.current
    if (!drag || drag.pointerId !== event.pointerId) return
    dragState.current = null
    document.body.style.userSelect = ''
    document.body.style.cursor = ''
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId)
    }
    if (!cancelled && !drag.moved) toggleWidth()
  }

  const panelStyle: CSSProperties = { width: `${width}px` }

  return {
    containerRef,
    panelStyle,
    handleProps: {
      width,
      min: minWidth,
      max: maxWidth,
      onPointerDown,
      onPointerMove,
      onPointerUp: (event: PointerEvent<HTMLDivElement>) =>
        endDrag(event, false),
      onPointerCancel: (event: PointerEvent<HTMLDivElement>) =>
        endDrag(event, true),
      onLostPointerCapture: (event: PointerEvent<HTMLDivElement>) =>
        endDrag(event, true),
      onKeyDown,
    },
  }
}
