import { defineStore } from 'pinia';
import api from '@/api';

export const useUrlStore = defineStore('urls', {
  state: () => ({
    items: [],
    loading: false,
    feedback: '',
    error: ''
  }),
  actions: {
    async fetchUrls() {
      this.loading = true;
      this.error = '';
      try {
        const { data } = await api.get('/api/v1/urls');
        this.items = data;
      } catch (error) {
        this.error = error.response?.data?.detail || 'Failed to fetch URLs';
        if (error.response?.status === 401) {
          sessionStorage.removeItem('authenticated');
          sessionStorage.removeItem('username');
          window.location.href = '/login';
        }
      } finally {
        this.loading = false;
      }
    },
    async shorten(url) {
      this.feedback = '';
      this.error = '';
      try {
        await api.post('/api/v1/urls/shorten', { url });
        await this.fetchUrls();
        this.feedback = 'URL shortened successfully.';
      } catch (error) {
        this.error = error.response?.data?.detail || 'Failed to shorten URL';
      }
    },
    async expire(code) {
      this.feedback = '';
      this.error = '';
      try {
        await api.delete(`/api/v1/urls/${code}`);
        await this.fetchUrls();
        this.feedback = 'URL expired and list refreshed.';
      } catch (error) {
        this.error = error.response?.data?.detail || 'Failed to expire URL';
      }
    }
  }
});

