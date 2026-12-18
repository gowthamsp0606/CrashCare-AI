/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: ['class', '[data-theme="dark"]'],
  content: [
    './src/pages/**/*.{js,ts,jsx,tsx,mdx}',
    './src/components/**/*.{js,ts,jsx,tsx,mdx}',
    './src/app/**/*.{js,ts,jsx,tsx,mdx}',
  ],
  theme: {
    extend: {
      colors: {
        'powder-blue': '#B0D4E3',
        'light-powder': '#E6F3F8',
        'surface-soft': '#F6F9FB',
        'deep-navy': '#1B3A52',
        'charcoal': '#36454F',
        'ops-teal': '#168C83',
        'ops-teal-soft': '#ECFDF8',
        'ops-canvas': 'var(--ops-canvas)',
        'ops-surface': 'var(--ops-surface)',
        'ops-elevated': 'var(--ops-elevated)',
        'ops-border': 'var(--ops-border)',
        'ops-text': 'var(--ops-text)',
        'ops-muted': 'var(--ops-muted)',
      },
      boxShadow: {
        'card': '0 1px 4px rgba(27, 58, 82, 0.04), 0 4px 16px -4px rgba(27, 58, 82, 0.05)',
        'card-hover': '0 6px 20px -4px rgba(27, 58, 82, 0.10)',
        'soft': '0 1px 2px rgba(27, 58, 82, 0.04)',
      },
      animation: {
        'fade-in': 'fadeIn 0.28s ease-out',
        'slide-up': 'slideUp 0.28s ease-out',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        slideUp: {
          '0%': { transform: 'translateY(8px)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' },
        },
      },
    },
  },
  plugins: [],
};
