<script setup>
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';

import { useAuthStore } from '@/store/auth';
import { useUrlStore } from '@/store/urls';

const router = useRouter();
const authStore = useAuthStore();
const urlStore = useUrlStore();
const newUrl = ref('');

onMounted(async () => {
  await urlStore.fetchUrls();
});

const logout = async () => {
  await authStore.logout();
  router.push({ name: 'login' });
};

const submitShorten = async () => {
  if (!newUrl.value) return;
  await urlStore.shorten(newUrl.value);
  newUrl.value = '';
};

const expireNow = async (code) => {
  await urlStore.expire(code);
};
</script>

<template>
  <div class="min-h-screen bg-slate-100 p-6">
    <div class="mx-auto max-w-6xl space-y-4">
      <div class="flex items-center justify-between">
        <h1 data-testid="dashboard-title" class="text-2xl font-semibold">Dashboard</h1>
        <button data-testid="logout-button" class="rounded bg-slate-900 px-4 py-2 text-white" @click="logout">Logout</button>
      </div>

      <div class="rounded-xl bg-white p-4 shadow-sm">
        <form class="flex gap-2" @submit.prevent="submitShorten">
          <input
            v-model="newUrl"
            data-testid="shorten-input"
            type="url"
            class="flex-1 rounded border border-slate-300 px-3 py-2"
            placeholder="https://www.example.com/path?q=search"
            required
          />
          <button data-testid="shorten-submit" class="rounded bg-blue-600 px-4 py-2 text-white" type="submit">Shorten</button>
        </form>
      </div>

      <div class="rounded-xl bg-white p-4 shadow-sm">
        <p v-if="urlStore.loading" class="text-sm text-slate-500">Loading URLs...</p>
        <p v-else-if="urlStore.items.length === 0" data-testid="empty-state" class="text-sm text-slate-500">No URLs exist yet.</p>
        <table v-else data-testid="urls-table" class="w-full table-auto text-left text-sm">
          <thead>
            <tr class="border-b border-slate-200">
              <th class="p-2">Original URL</th>
              <th class="p-2">Short URL</th>
              <th class="p-2">Expiry</th>
              <th class="p-2">Status</th>
              <th class="p-2">Action</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in urlStore.items" :key="item.code" class="border-b border-slate-100">
              <td class="p-2">{{ item.original_url }}</td>
              <td class="p-2">{{ item.short_url }}</td>
              <td class="p-2">{{ new Date(item.expires_at).toLocaleString() }}</td>
              <td class="p-2">
                <span :class="item.status === 'active' ? 'text-green-600' : 'text-red-600'">{{ item.status }}</span>
              </td>
              <td class="p-2">
                <button
                  data-testid="expire-button"
                  class="rounded bg-red-600 px-3 py-1 text-white disabled:cursor-not-allowed disabled:bg-slate-300"
                  :disabled="item.status === 'expired'"
                  @click="expireNow(item.code)"
                >
                  Expire now
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-if="urlStore.feedback" data-testid="feedback" class="mt-3 text-sm text-green-600">{{ urlStore.feedback }}</p>
        <p v-if="urlStore.error" data-testid="error" class="mt-3 text-sm text-red-600">{{ urlStore.error }}</p>
      </div>
    </div>
  </div>
</template>

