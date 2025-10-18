import './globals.css'
export const metadata = { title: 'Invoice AI' }
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-gray-50 text-gray-900">
        <div className="max-w-5xl mx-auto p-6">
          <header className="flex items-center justify-between mb-6">
            <h1 className="text-2xl font-semibold">Invoice AI</h1>
            <a href="https://ollama.com" target="_blank" className="text-sm text-gray-500 hover:text-gray-700">Powered by Ollama</a>
          </header>
          {children}
        </div>
      </body>
    </html>
  )
}
