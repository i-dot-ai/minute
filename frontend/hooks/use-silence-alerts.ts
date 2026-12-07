import { useCallback, useEffect, useState } from 'react'
import posthog from 'posthog-js'

const STORAGE_KEY = 'silence-alerts-enabled'

export function useSilenceAlerts() {
  const [permission, setPermission] = useState<
    NotificationPermission | 'unsupported'
  >('unsupported')
  const [optedOut, setOptedOut] = useState(false)

  useEffect(() => {
    if (!('Notification' in window)) return
    setPermission(Notification.permission)
    setOptedOut(localStorage.getItem(STORAGE_KEY) === 'false')
  }, [])

  const enabled = permission === 'granted' && !optedOut

  const setEnabled = async (on: boolean) => {
    localStorage.setItem(STORAGE_KEY, String(on))
    setOptedOut(!on)
    if (on && Notification.permission === 'default') {
      setPermission(await Notification.requestPermission())
    }
  }

  const notify = useCallback(
    (body: string) => {
      if (!enabled || !document.hidden) return
      new Notification('Minute: no audio detected', { body })
      posthog.capture('silence_notification_shown')
    },
    [enabled]
  )

  return { permission, enabled, setEnabled, notify }
}
