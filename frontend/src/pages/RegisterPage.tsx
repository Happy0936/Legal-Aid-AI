import React, { useState, useContext } from 'react';
import { useNavigate } from "react-router-dom";
import NetworkService from "@/NetworkService";
import { AuthContext } from '../App';

export default function RegisterPage() {
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const { setAuth } = useContext(AuthContext);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage('');
    setLoading(true);
    const network = new NetworkService();
    network.request('ipc/register', 'POST', { username, email, password }, {}, (error: any, responseData: any) => {
      setLoading(false);
      if (error) {
        setErrorMessage(error?.error || "Couldn't reach the server. Please try again in a minute.");
        return;
      }
      // Registration returns a token, so sign the user straight in
      setAuth({ isAuthenticated: true, token: responseData.token, email: email.trim().toLowerCase() });
      navigate('/');
    });
  };

  return (
    <div className="flex flex-col items-center p-4">
      <h2 className="text-2xl font-bold mb-4">Register</h2>
      {errorMessage && <div className="text-red-500 mb-4 max-w-md text-center">{errorMessage}</div>}
      <form onSubmit={handleSubmit} className="flex flex-col gap-4 w-full max-w-md">
        <div>
          <label>Username:</label>
          <input
            type="text"
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            className="w-full p-2 border rounded-md"
          />
        </div>
        <div>
          <label>Email:</label>
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full p-2 border rounded-md"
          />
        </div>
        <div>
          <label>Password:</label>
          <input
            type="password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full p-2 border rounded-md"
          />
          <p className="text-xs text-gray-500 mt-1">At least 8 characters, not all numbers, and not a common password.</p>
        </div>
        <button type="submit" disabled={loading} className="bg-blue-500 text-white p-2 rounded-md disabled:opacity-60">
          {loading ? 'Creating account…' : 'Register'}
        </button>
      </form>
      <button onClick={() => navigate('/login')} className="mt-4 bg-gray-500 text-white p-2 rounded-md">Go to Login</button>
    </div>
  );
}
