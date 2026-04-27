import axios from 'axios';

const browserDefaultBaseUrl = typeof window !== 'undefined'
  ? `${window.location.protocol}//${window.location.hostname}:8000`
  : 'http://localhost:8000';

const apiBaseUrl = typeof process !== 'undefined' && process.env && process.env.API_BASE_URL
  ? process.env.API_BASE_URL
  : browserDefaultBaseUrl;

const normalizedBaseUrl = apiBaseUrl.replace(/\/+$/, '');
const versionedApiBaseUrl = /\/api\/v1$/.test(normalizedBaseUrl)
  ? normalizedBaseUrl
  : `${normalizedBaseUrl}/api/v1`;

const api = axios.create({
  baseURL: versionedApiBaseUrl,
  withCredentials: true
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      sessionStorage.removeItem('authenticated');
      sessionStorage.removeItem('username');
    }
    return Promise.reject(error);
  }
);

export default api;

