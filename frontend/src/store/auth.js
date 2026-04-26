import { defineStore } from 'pinia';
import api from '@/api';

export const useAuthStore = defineStore('auth', {
  state: () => ({
    authenticated: sessionStorage.getItem('authenticated') === 'true',
    error: ''
  }),
  getters: {
    isAuthenticated: (state) => Boolean(state.authenticated)
  },
  actions: {
    async login(username, password) {
      this.error = '';
      try {
        await api.post('/api/v1/auth/login', { username, password });
        this.authenticated = true;
        sessionStorage.setItem('authenticated', 'true');
        sessionStorage.setItem('username', username);
        return true;
      } catch (error) {
        this.error = error.response?.data?.detail || 'Login failed';
        return false;
      }
    },
    async logout() {
      try {
        await api.post('/api/v1/auth/logout');
      } finally {
        this.authenticated = false;
        sessionStorage.removeItem('authenticated');
        sessionStorage.removeItem('username');
      }
    }
  }
});

