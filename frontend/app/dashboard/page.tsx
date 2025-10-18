"use client";
import axios from 'axios';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';

const API = process.env.NEXT_PUBLIC_API_BASE || 'http://localhost:8000';

type Item = {
  id: string;
  filename: string;
  invoice_date?: string | null;
  invoice_number?: string | null;
  amount?: string | null;
  due_date?: string | null;
};

export default function DashboardPage() {
  const router = useRouter();
  const [token, setToken] = useState<string | null>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const client = axios.create({ baseURL: API });

  useEffect(() => {
    const t = localStorage.getItem('token');
    if (!t) {
      router.replace('/login');
    } else {
      setToken(t);
    }
  }, [router]);

  const logout = () => {
    localStorage.removeItem('token');
    router.replace('/login');
  };

  const loadItems = useCallback(async () => {
    if (!token) return;
    try {
      const res = await client.get('/api/invoices/', { headers: { Authorization: `Bearer ${token}` } });
      setItems(res.data);
    } catch (e) {}
  }, [token]);

  useEffect(() => { if (token) loadItems(); }, [token, loadItems]);

  const upload = async () => {
    if (!file || !token) return;
    setLoading(true);
    setError(null);
    try {
      const form = new FormData();
      form.append('file', file);
      await client.post('/api/invoices/upload/', form, { headers: { Authorization: `Bearer ${token}` } });
      setFile(null);
      await loadItems();
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Upload failed');
    } finally {
      setLoading(false);
    }
  };

  const dropRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = dropRef.current;
    if (!el) return;
    const prevent = (e: DragEvent) => { e.preventDefault(); e.stopPropagation(); };
    const drop = (e: DragEvent) => {
      prevent(e);
      const f = e.dataTransfer?.files?.[0];
      if (f) setFile(f);
    };
    el.addEventListener('dragenter', prevent);
    el.addEventListener('dragover', prevent);
    el.addEventListener('drop', drop);
    return () => {
      el.removeEventListener('dragenter', prevent);
      el.removeEventListener('dragover', prevent);
      el.removeEventListener('drop', drop);
    };
  }, []);

  return (
    <main className="grid gap-6">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">Dashboard</h1>
        <button onClick={logout} className="px-3 py-2 rounded bg-gray-100 hover:bg-gray-200">Logout</button>
      </div>
      <section className="grid gap-3 md:grid-cols-2">
        <div className="bg-white rounded-xl shadow p-5">
          <h2 className="font-medium mb-3">Upload invoice</h2>
          <div ref={dropRef} className="border border-dashed rounded-xl p-6 text-center text-gray-500 hover:border-gray-400">
            Drag & drop PDF/Image here
          </div>
          <div className="flex items-center gap-3 mt-3">
            <input className="block" type="file" onChange={e => setFile(e.target.files?.[0] || null)} />
            <button className="px-3 py-2 rounded bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-50" onClick={upload} disabled={!token || !file || loading}>
              {loading ? 'Uploading…' : 'Upload'}
            </button>
          </div>
          {file && <div className="text-xs text-gray-500 mt-2">Selected: {file.name}</div>}
          {error && <div className="text-sm text-red-600 mt-2">{error}</div>}
        </div>
        <div className="bg-white rounded-xl shadow p-5">
          <h2 className="font-medium mb-3">Tips</h2>
          <ul className="list-disc list-inside text-sm text-gray-600">
            <li>Supports PDF or image invoices</li>
            <li>Uses OCR + LLM (Ollama) to extract fields</li>
            <li>Results saved to MongoDB</li>
          </ul>
        </div>
      </section>
      <section className="bg-white rounded-xl shadow p-5">
        <h2 className="font-medium mb-3">History</h2>
        {items.length === 0 ? (
          <div className="text-sm text-gray-500">No items yet. Upload an invoice to see results.</div>
        ) : (
          <div className="grid md:grid-cols-2 gap-4">
            {items.map(x => (
              <article key={x.id} className="border rounded-lg p-4">
                <div className="font-medium">{x.filename}</div>
                <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
                  <dt className="text-gray-500">Invoice date</dt><dd>{x.invoice_date || '-'}</dd>
                  <dt className="text-gray-500">Invoice number</dt><dd>{x.invoice_number || '-'}</dd>
                  <dt className="text-gray-500">Amount</dt><dd>{x.amount || '-'}</dd>
                  <dt className="text-gray-500">Due date</dt><dd>{x.due_date || '-'}</dd>
                </dl>
              </article>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
