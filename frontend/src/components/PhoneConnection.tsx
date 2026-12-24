import { useEffect } from 'react'
import { AlertTriangle, CheckCircle2, Loader2 } from 'lucide-react'
import { fetchLinkedAccounts, type LinkedAccount, type PhoneResult } from '../api'

const RESULTS: Record<PhoneResult, { ok: boolean; text: string }> = {
  saved: { ok: true, text: 'Connected. The latest bank alert is in Transactions.' },
  duplicate: { ok: true, text: 'Connected. The latest alert was already in Transactions.' },
  test: { ok: true, text: 'Connected. Your test arrived, and bank alerts will follow.' },
  ignored: { ok: true, text: 'Connected. The latest message was not a payment, so it was not added.' },
  unread: {
    ok: false,
    text: 'Connected, but we could not read the latest bank alert. Import a statement to add that payment.',
  },
  empty: {
    ok: false,
    text: 'Your phone reached Tally, but the message was empty. Check that the body field holds the message.',
  },
  placeholder: {
    ok: false,
    text: 'Your phone sent the template instead of the message. Set the body again: the blue chip on iPhone, the copied text on Android.',
  },
}

/** Says what the phone last sent, and keeps checking while the setup steps are open. */
export function PhoneConnection({
  account,
  onUpdate,
}: {
  account: LinkedAccount
  onUpdate: (accounts: LinkedAccount[]) => void
}) {
  useEffect(() => {
    const id = window.setInterval(() => {
      if (document.hidden) return
      void fetchLinkedAccounts(true)
        .then((res) => onUpdate(res.items))
        .catch(() => undefined)
    }, 5000)
    return () => window.clearInterval(id)
  }, [onUpdate])

  const result = account.last_result ? RESULTS[account.last_result] : null
  const Icon = result ? (result.ok ? CheckCircle2 : AlertTriangle) : Loader2
  const tone = result
    ? result.ok
      ? 'border-[var(--credit)]/30 bg-[var(--credit-soft)] text-[var(--credit)]'
      : 'border-[var(--debit)]/30 bg-[var(--debit-soft)] text-[var(--debit)]'
    : 'border-[var(--border)] bg-[var(--surface-2)] text-[var(--muted)]'

  return (
    <div role="status" className={`flex items-start gap-2 rounded-xl border px-3 py-2.5 text-sm ${tone}`}>
      <Icon size={16} className={`mt-0.5 shrink-0 ${result ? '' : 'animate-spin'}`} aria-hidden />
      <span>
        {result?.text ?? 'Waiting for the first message from this phone…'}
        {account.last_contact_at ? (
          <span className="block text-xs opacity-80">
            {new Date(account.last_contact_at).toLocaleString('en-IN')}
          </span>
        ) : null}
      </span>
    </div>
  )
}
