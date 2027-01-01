import { Component, type ReactNode } from 'react'
import { tools } from '../lib/tools'
import { Button } from './controls'

/** One part that fails must not take "You are needed" with it. It tries again by itself, because the next poll may bring data that works. */
export class Boundary extends Component<{ name: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  timer = 0
  static getDerivedStateFromError() { return { failed: true } }
  componentDidCatch(e: unknown) { console.error(this.props.name, e); this.timer = window.setTimeout(this.again, 10000) }
  componentWillUnmount() { clearTimeout(this.timer) }
  again = () => { clearTimeout(this.timer); this.setState({ failed: false }) }
  render() {
    if (!this.state.failed) return this.props.children
    return <div role="alert" className="card m-3 flex flex-wrap items-center gap-x-4 gap-y-2 p-3"><p className="min-w-0 flex-1 basis-52">{this.props.name} could not be shown. Look in {tools.who} if you expect an alert.</p><Button onClick={this.again}>Try again</Button></div>
  }
}
