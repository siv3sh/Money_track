/** End-to-end setup copy — single source for Setup, Getting Started, and Accounts. */

/** Gmail search for bank payment alerts. Banks moved to .bank.in; older senders are kept too. */
export const GMAIL_BANK_FILTER =
  'from:(bank.in OR hdfcbank OR icicibank OR axisbank OR kotak OR sbi.co.in OR federalbank OR southindianbank OR sib.co.in) (debited OR credited OR spent)'

/** iCloud link to the ready-made iPhone shortcut. Unset: the guide shows how to build it. */
export const IOS_SHORTCUT_URL =
  (import.meta.env.VITE_IOS_SHORTCUT_URL as string | undefined)?.trim() || ''

/** MacroDroid regex: only messages about money leave the phone. */
export const ANDROID_SMS_REGEX = '(?i)\\b(rs|inr)\\.?\\s?\\d|₹|debited|credited'

export type GuideStep = {
  title: string
  body?: string
  bullets?: string[]
  tip?: string
  warning?: string
}

export type SetupChapter = {
  id: string
  part: number
  title: string
  summary: string
  optional?: boolean
  steps: GuideStep[]
  cta?: { label: string; to: string }
}

export const SETUP_INTRO = {
  title: 'Set up Tally',
  subtitle:
    'About 10 minutes, once. First your phone for instant alerts, then bank email so small payments are not missed.',
}

/** MacroDroid HTTP body. {sms_number} and {sms_message} are MacroDroid's own variable names. */
export const ANDROID_SMS_JSON_BODY =
  '{"sender":"{sms_number}","body":"{sms_message}"}'

const IPHONE_ACTION_STEP: GuideStep = IOS_SHORTCUT_URL
  ? {
      title: 'Add the Tally shortcut to your iPhone',
      bullets: [
        'Tap “Get the Tally shortcut” above, then Add Shortcut.',
        'When it asks for your link, paste your Tally SMS link.',
      ],
    }
  : {
      title: 'Make a shortcut that sends one message to Tally',
      bullets: [
        'Open the Shortcuts app → + → name it “Tally”.',
        'Add the action “Get Contents of URL” and paste your Tally SMS link as the URL.',
        'Open its options: Method → POST, Request Body → JSON.',
        'Add one Text field named body. For its value pick the blue Shortcut Input chip.',
      ],
      warning: 'Pick the blue chip. Typing the words “Shortcut Input” sends only those words.',
    }

export const IPHONE_SMS_STEPS: GuideStep[] = [
  IPHONE_ACTION_STEP,
  {
    title: 'Run it when a bank message arrives',
    bullets: [
      'Shortcuts → Automation → + → Message.',
      'Leave the sender open. Under Message Contains type Rs',
      'Choose Run Immediately, tap Next, then pick your Tally shortcut.',
      'Do the same again with INR. If you bank with SBI, once more with debited.',
    ],
    tip: 'Banks word alerts differently, so two or three automations catch them all. Tally stores each payment once.',
  },
  {
    title: 'Send yourself a test',
    bullets: [
      'Text your own number: TALLY TEST Rs 1',
      'This page turns green when it arrives. No need to wait for a bank message.',
    ],
  },
]

export const ANDROID_SMS_STEPS: GuideStep[] = [
  {
    title: 'Install MacroDroid from the Play Store',
    body: 'It is free for this. Allow SMS when it asks. Open Tally on the same phone so you can copy the texts below.',
  },
  {
    title: 'Add a macro that starts on an SMS',
    bullets: [
      'Add Macro → Trigger → SMS Received → Any Number.',
      'For the message text choose Contains, turn on Enable Regex and paste the Tally filter.',
    ],
    tip: 'With the filter, only messages about money leave your phone.',
  },
  {
    title: 'Send it to Tally',
    bullets: [
      'Action → HTTP Request → method POST.',
      'URL: paste your Tally SMS link.',
      'Content type: application/json. Content body: paste the Tally body text.',
      'Save the macro and turn it on.',
    ],
    tip: 'Copy the body text with the button. The names in curly brackets must stay exactly as they are.',
  },
  {
    title: 'Keep MacroDroid running',
    bullets: ['Phone Settings → Apps → MacroDroid → Battery → Unrestricted.'],
    warning: 'Xiaomi, Oppo, Vivo and Realme phones also need Autostart turned on for MacroDroid.',
  },
  {
    title: 'Send yourself a test',
    bullets: [
      'Text your own number: TALLY TEST Rs 1',
      'This page turns green when it arrives. No need to wait for a bank message.',
    ],
  },
]

export const GMAIL_FORWARD_STEPS: GuideStep[] = [
  {
    title: 'Turn on email alerts at your bank',
    body: 'In your bank’s app or net banking, check that your email address is there and that transaction alerts by email are on.',
  },
  {
    title: 'Give Gmail your Tally address',
    bullets: [
      'On a computer, open Gmail → Settings → See all settings → Forwarding and POP/IMAP.',
      'Add a forwarding address → paste your Tally address.',
      'Gmail sends a code to that address. It appears on this page within a minute. Type it into Gmail and press Verify.',
    ],
    warning: 'Leave “Disable forwarding” selected. The next step forwards bank alerts only, not your whole inbox.',
  },
  {
    title: 'Forward bank alerts only',
    bullets: [
      'Settings → Filters and Blocked Addresses → Create a new filter.',
      'Paste the Tally filter into “Has the words”, then Create filter.',
      'Tick “Forward it to”, choose your Tally address, then Create filter.',
    ],
  },
]

export const FULL_SETUP_JOURNEY: SetupChapter[] = [
  {
    id: 'account',
    part: 1,
    title: 'Create your account',
    summary: 'You are signed in. Your data is private to this login — other users never see your transactions.',
    steps: [
      {
        title: 'Use a strong password',
        body: 'You can reset it anytime from the login page if you forget.',
      },
      {
        title: 'Invite code',
        body: 'If signup asked for an invite code, your admin gave you one. Open signup is used when no code is required.',
      },
    ],
  },
  {
    id: 'sms',
    part: 2,
    title: 'Connect bank SMS (main feed)',
    summary:
      'Most Indian banks text every debit and credit. Copy your private link into Shortcuts (iPhone) or MacroDroid (Android).',
    steps: [
      {
        title: 'Open Phones & email',
        body: 'Tap Copy SMS link for your phone. Treat the link like a password.',
        tip: 'Use the phone that actually receives HDFC / ICICI / SBI SMS.',
      },
      {
        title: 'Paste into Shortcuts or MacroDroid',
        body: 'Accounts shows platform steps under each phone. On Android, also copy the JSON body template.',
      },
      {
        title: 'Send yourself a test',
        body: 'Text your own number: TALLY TEST Rs 1. The phone’s card turns green when it arrives.',
      },
    ],
    cta: { label: 'Open Phones & email', to: '/accounts' },
  },
  {
    id: 'email',
    part: 3,
    title: 'Connect bank email (for small payments)',
    summary:
      'From January 2027 banks may stop SMS for payments of ₹500 or less. They must still email you every payment, so email fills the gap.',
    steps: GMAIL_FORWARD_STEPS,
    cta: { label: 'Set up bank email', to: '/accounts' },
  },
  {
    id: 'verify',
    part: 4,
    title: 'Make sure it is working',
    summary: 'Two quick checks so you trust the dashboard before you rely on it.',
    steps: [
      {
        title: 'Transactions list',
        body: 'You should see at least one debit or credit with the right amount. Tap it to check category.',
      },
      {
        title: 'Spending page',
        body: 'After a few transactions, categories and merchants start to fill in.',
      },
      {
        title: 'Fix categories',
        body: 'On Transactions, change any wrong category — Tally learns from your corrections.',
        tip: 'Do this for 3–5 merchants in the first week for best accuracy.',
      },
    ],
    cta: { label: 'View Transactions', to: '/transactions' },
  },
  {
    id: 'profile',
    part: 5,
    title: 'Personalise (5 minutes)',
    summary: 'Optional but helpful: salary keywords, budgets, and which menu items you want.',
    optional: true,
    steps: [
      {
        title: 'Profile → Salary',
        body: 'Add your employer name or salary SMS keywords so income is tagged correctly.',
      },
      {
        title: 'Profile → Budgets',
        body: 'Set soft caps per category if you want Spending to warn you early.',
      },
      {
        title: 'Customise menu',
        body: 'Avatar → Customise menu to hide Phones & email or Import if you want a shorter sidebar.',
      },
    ],
    cta: { label: 'Open Profile', to: '/profile' },
  },
  {
    id: 'import',
    part: 6,
    title: 'Statement history (optional)',
    summary: 'Bulk history — not required for day-to-day spend tracking.',
    optional: true,
    steps: [
      {
        title: 'Import bank CSV/PDF',
        body: 'Import page → upload a statement for backfill or cards that do not SMS.',
      },
    ],
    cta: { label: 'Go to Import', to: '/import' },
  },
]

export const TROUBLESHOOTING: GuideStep[] = [
  {
    title: 'No SMS showing up',
    bullets: [
      'Confirm the automation uses POST, not GET.',
      'On Android, check MacroDroid battery / background permissions.',
      'Copy the SMS link again from Accounts — if you rotated links, update Shortcuts/MacroDroid.',
      'Text yourself TALLY TEST Rs 1 and look at the phone’s card in Accounts. It says what arrived.',
    ],
  },
  {
    title: 'Email not parsing',
    bullets: [
      'Gmail forwards to your personal @ address from Accounts — never paste the onrender.com webhook link.',
      'Only forward real debit/credit alerts — OTP and marketing emails are skipped on purpose.',
      'Paste one alert on Accounts to check that it can be read.',
    ],
  },
  {
    title: 'Small payments are missing',
    body: 'Your bank may no longer send SMS for payments of ₹500 or less. Connect bank email, or import a statement.',
  },
  {
    title: 'Duplicate transactions',
    body: 'A payment that arrives by SMS and email is stored once. If you still see two, delete one in Transactions.',
  },
  {
    title: 'Wrong category',
    body: 'Change it on Transactions — the app remembers merchant → category for next time.',
  },
]

export const SETUP_PROGRESS_LABELS = [
  'Choose phone',
  'Name phone',
  'Copy link & phone steps',
] as const
