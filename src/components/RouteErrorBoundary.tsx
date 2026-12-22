import { Component, Suspense, useEffect, useState, type ReactNode } from 'react'
import type { View } from '../types'

type Props = { children: ReactNode, reload?: () => void }

export function routeKey(view: View) {
  return view === 'poc' ? 'portfolio' : view
}

export class RouteErrorBoundary extends Component<Props> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error: unknown) {
    console.error('Route failed', error instanceof Error ? error.name : 'UnknownError')
  }

  render() {
    if (!this.state.failed) return this.props.children
    const reload = this.props.reload ?? (() => window.location.reload())
    return (
      <div role="alert" className="flex-1 p-6">
        <p>This view could not be loaded or displayed. Try another view or reload to return to the start page.
          In live mode, reloading signs you out and you must sign in again.</p>
        <button type="button" className="mt-4 rounded border px-4 py-2" onClick={reload}>
          Reload page
        </button>
      </div>
    )
  }
}

function Loading({ announce }: { announce: (message: string) => void }) {
  useEffect(() => {
    announce('Loading view…')
    return () => announce('')
  }, [announce])
  return <div className="flex-1 p-6" aria-hidden="true">Loading view…</div>
}

export function LazyRouteFrame({ view, children, reload }: Props & { view: View }) {
  const [message, announce] = useState('')
  return (
    <>
      <span className="sr-only" aria-live="polite">{message}</span>
      <RouteErrorBoundary key={routeKey(view)} reload={reload}>
        <Suspense fallback={<Loading announce={announce} />}>{children}</Suspense>
      </RouteErrorBoundary>
    </>
  )
}
