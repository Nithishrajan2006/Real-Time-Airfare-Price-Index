import { X, CheckCircle, AlertCircle, Info } from 'lucide-react'
import type { Toast } from '../hooks/useToast'

interface Props {
  toasts: Toast[]
  onRemove: (id: number) => void
}

const icons = {
  success: <CheckCircle className="w-5 h-5 text-emerald-600" />,
  error: <AlertCircle className="w-5 h-5 text-red-600" />,
  info: <Info className="w-5 h-5 text-[#2563EB]" />,
}

const bg = {
  success: 'bg-emerald-50 border-emerald-200',
  error: 'bg-red-50 border-red-200',
  info: 'bg-[#EFF6FF] border-[#2563EB]/25',
}

export default function ToastContainer({ toasts, onRemove }: Props) {
  if (!toasts.length) return null
  return (
    <div className="fixed bottom-6 right-6 z-50 flex flex-col gap-3 max-w-sm">
      {toasts.map(t => (
        <div
          key={t.id}
          className={`flex items-start gap-3 px-4 py-3 rounded-xl border shadow-lg animate-in slide-in-from-right ${bg[t.type]}`}
        >
          {icons[t.type]}
          <p className="flex-1 text-sm text-[#101B3D] leading-snug">{t.message}</p>
          <button
            onClick={() => onRemove(t.id)}
            className="text-slate-400 hover:text-slate-700 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      ))}
    </div>
  )
}
