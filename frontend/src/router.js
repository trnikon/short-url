import { createRouter, createWebHistory } from 'vue-router';

import LoginView from '@/views/LoginView.vue';
import DashboardView from '@/views/DashboardView.vue';

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: LoginView },
    { path: '/', name: 'dashboard', component: DashboardView, meta: { requiresAuth: true } }
  ]
});

router.beforeEach((to, _from, next) => {
  const authenticated = sessionStorage.getItem('authenticated') === 'true';
  if (to.meta.requiresAuth && !authenticated) {
    return next({ name: 'login' });
  }
  if (to.name === 'login' && authenticated) {
    return next({ name: 'dashboard' });
  }
  next();
});

export default router;

