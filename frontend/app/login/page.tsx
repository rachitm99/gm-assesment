"use client";
import axios from 'axios';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';

const API = process.env.NEXT_PUBLIC_API_BASE || 'http://localhost:8000';

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const client = axios.create({ baseURL: API });

  useEffect(() => {
    const t = localStorage.getItem('token');
    if (t) router.replace('/dashboard');
  }, [router]);

  const onLogin = async () => {
    setError(null);
    setLoading(true);
    try {
      const res = await client.post('/api/auth/token/', { username, password });
      localStorage.setItem('token', res.data.access);
      router.replace('/dashboard');
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Login failed');
    } finally {
      setLoading(false);
    }
  };

  const onRegister = async () => {
    setError(null);
    setLoading(true);
    try {
      await client.post('/api/auth/register/', { username, password });
      await onLogin();
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Registration failed');
      setLoading(false);
    }
  };

  return (
    <main className="max-w-md mx-auto mt-16">
      <div className="bg-white rounded-xl shadow p-6">
        <h1 className="text-xl font-semibold mb-4">Sign in</h1>
        <div className="grid gap-3">
          <input className="border rounded px-3 py-2" placeholder="Username" value={username} onChange={e => setUsername(e.target.value)} />
          <input className="border rounded px-3 py-2" type="password" placeholder="Password" value={password} onChange={e => setPassword(e.target.value)} />
          {error && <div className="text-sm text-red-600">{error}</div>}
          <div className="flex gap-2">
            <button disabled={loading} className="px-3 py-2 rounded bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50" onClick={onLogin}>Login</button>
            <button disabled={loading} className="px-3 py-2 rounded bg-gray-100 hover:bg-gray-200 disabled:opacity-50" onClick={onRegister}>Register</button>
          </div>
        </div>
      </div>
    </main>
  );
}
