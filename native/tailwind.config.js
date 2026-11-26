/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./App.tsx', './src/**/*.{ts,tsx}'],
  presets: [require('nativewind/preset')],
  theme: {
    extend: {
      colors: {
        // Apple HIG (iOS 26) semantic tokens aligned with PathGuide high-contrast roles
        'pg-bg': '#f2f2f7',
        'pg-bg-dark': '#000000',
        'pg-panel': '#ffffff',
        'pg-panel-dark': '#1c1c1e',
        'pg-ink': '#000000',
        'pg-ink-dark': '#ffffff',
        'pg-mute': '#586178',
        'pg-mute-dark': '#98a3b8',
        'pg-line': '#e5e5ea',
        'pg-line-dark': '#38383a',
        'pg-acc': '#007aff',
        'pg-acc-dark': '#0a84ff',
        'pg-on': '#ffffff',
        'pg-on-dark': '#ffffff',
        'pg-ok': '#248a3d',
        'pg-ok-dark': '#30d158',
        'pg-okbg': '#e6f4ea',
        'pg-okbg-dark': '#0f2d1b',
        'pg-warn': '#b25000',
        'pg-warn-dark': '#ff9f0a',
        'pg-warnbg': '#fff4e5',
        'pg-warnbg-dark': '#2d200b',
        'pg-bad': '#d70015',
        'pg-bad-dark': '#ff453a',
        'pg-badbg': '#fdecea',
        'pg-badbg-dark': '#3a1414',
      },
    },
  },
  plugins: [],
};
