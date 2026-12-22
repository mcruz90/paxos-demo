import { describe, expect, it, vi } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import { RouteErrorBoundary, routeKey } from './RouteErrorBoundary'

describe('route recovery', () => {
  it('warns about live sign-out and reloads only on request', () => {
    const reload = vi.fn()
    const boundary = new RouteErrorBoundary({ children: 'Ready', reload })
    boundary.state = RouteErrorBoundary.getDerivedStateFromError()
    const alert = boundary.render() as React.ReactElement<{ children: [React.ReactNode, React.ReactElement<{ onClick: () => void }>] }>
    const html = renderToStaticMarkup(alert)
    expect(html).toContain('role="alert"')
    expect(html).toContain('<button type="button"')
    expect(html).toContain('signs you out')
    expect(reload).not.toHaveBeenCalled()
    alert.props.children[1].props.onClick()
    expect(reload).toHaveBeenCalledOnce()
  })

  it('logs the error name without the message or stack', () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      new RouteErrorBoundary({ children: null }).componentDidCatch(new TypeError('private'))
      expect(log.mock.calls).toEqual([['Route failed', 'TypeError']])
    } finally {
      log.mockRestore()
    }
  })

  it('keeps portfolio mounted across aliases but resets on leaving a failed route', () => {
    expect(routeKey('portfolio')).toBe(routeKey('poc'))
    expect(routeKey('build_home')).not.toBe(routeKey('portfolio'))
  })

  it('renders content until an error selects the recovery state', () => {
    expect(renderToStaticMarkup(<RouteErrorBoundary>Ready</RouteErrorBoundary>)).toBe('Ready')
    expect(RouteErrorBoundary.getDerivedStateFromError()).toEqual({ failed: true })
  })
})
