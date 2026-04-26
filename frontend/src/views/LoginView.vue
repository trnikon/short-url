<script setup>
import { reactive } from 'vue';
import { useRouter } from 'vue-router';

import { useAuthStore } from '@/store/auth';

const authStore = useAuthStore();
const router = useRouter();
const form = reactive({
  username: 'admin',
  password: ''
});

const submit = async () => {
  const ok = await authStore.login(form.username, form.password);
  if (ok) {
    router.push({ name: 'dashboard' });
  }
};
</script>

<template>
  <div class="min-h-screen flex items-center justify-center bg-slate-100 p-4">
    <div class="w-full max-w-md rounded-xl bg-white p-6 shadow-sm">
      <h1 class="mb-4 text-2xl font-semibold">Login</h1>
      <form class="space-y-3" @submit.prevent="submit">
        <input
          v-model="form.username"
          data-testid="login-username"
          class="w-full rounded border border-slate-300 px-3 py-2"
          type="text"
          placeholder="Username"
          required
        />
        <input
          v-model="form.password"
          data-testid="login-password"
          class="w-full rounded border border-slate-300 px-3 py-2"
          type="password"
          placeholder="Password"
          required
        />
        <button data-testid="login-submit" class="w-full rounded bg-slate-900 py-2 text-white" type="submit">Sign in</button>
      </form>
      <p v-if="authStore.error" class="mt-3 text-sm text-red-600">{{ authStore.error }}</p>
    </div>
  </div>
</template>

