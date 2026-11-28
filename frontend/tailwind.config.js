/** Palette is dictated by the Subscope specification. */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        bg: '#0B1220', surface: '#111C2E', raised: '#16243A', line: '#22314A',
        accent: '#14B8A6', blue: '#3B82F6', ink: '#F1F5F9', muted: '#94A3B8',
        warn: '#F59E0B', danger: '#EF4444', ok: '#22C55E',
      },
      fontFamily: { sans: ['"Manrope Variable"', 'Manrope', 'system-ui', 'Segoe UI', 'sans-serif'] },
      boxShadow: { panel: '0 1px 0 rgba(255,255,255,0.03) inset, 0 8px 24px -12px rgba(0,0,0,0.55)' },
    },
  },
  plugins: [],
}
