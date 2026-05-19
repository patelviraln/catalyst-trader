export default function App() {
  return (
    <div className="min-h-screen bg-gray-950 text-white flex flex-col">
      <header className="border-b border-gray-800 px-6 py-4">
        <h1 className="text-2xl font-bold tracking-tight">Catalyst Scanner</h1>
        <p className="text-sm text-gray-400 mt-0.5">S&P 500 Swing Trade Finder</p>
      </header>

      <main className="flex-1 flex items-center justify-center">
        <div className="text-center text-gray-500">
          <p className="text-lg font-medium">Dashboard coming in Phase 6</p>
          <p className="text-sm mt-2">Backend is live — check <code className="text-gray-300">/health</code></p>
        </div>
      </main>
    </div>
  );
}
