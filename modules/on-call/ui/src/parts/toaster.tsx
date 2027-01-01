import { CircleAlertIcon, CircleCheckIcon } from 'lucide-react'
import { Toaster as Sonner } from 'sonner'
import { useDark } from '../lib/theme'

/** One quiet place for every confirmation: below the bar, so that it covers no field and no button that is in use. */
export const Toaster = () => (
  <Sonner theme={useDark() ? 'dark' : 'light'} position="top-right" offset={{ top: 64, right: 20 }} mobileOffset={{ bottom: 'calc(76px + env(safe-area-inset-bottom))' }} icons={{ success: <CircleCheckIcon className="size-4 text-ok" />, error: <CircleAlertIcon className="size-4 text-bad" /> }}
    toastOptions={{ classNames: { toast: '!pointer-events-auto !rounded-control !border-line !bg-pop !text-fg !text-body !font-sans !p-3 !shadow-lg', title: '!font-normal', actionButton: '!bg-raised !text-fg !border !border-solid !border-field !rounded-row !h-7 !px-2.5 !text-body !font-medium' } }} />
)
