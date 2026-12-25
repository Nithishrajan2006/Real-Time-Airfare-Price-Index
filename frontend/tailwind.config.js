/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        brand: {
          50:  '#eff6ff',
          100: '#dbeafe',
          500: '#2563eb',
          600: '#1d4ed8',
          700: '#1e40af',
          900: '#101b3d',
        },
        navy: '#101B3D',
        navyDark: '#0B1430',
        navySoft: '#192954',
        electric: '#2563EB',
        electricDark: '#1D4ED8',
        skyCyan: '#22D3EE',
        flightOrange: '#FF8A3D',
        cloud: '#F4F7FC',
        cloudBorder: '#E1E8F5',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
      },
      animation: {
        'pulse-slow': 'pulse 3s cubic-bezier(0.4,0,0.6,1) infinite',
        'spin-fast': 'spin 0.6s linear infinite',
      },
    },
  },
  plugins: [],
}
