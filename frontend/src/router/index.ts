import { createRouter, createWebHistory } from "vue-router";
import AppLayout from "../components/AppLayout.vue";
import ChatView from "../views/ChatView.vue";
import SearchView from "../views/SearchView.vue";
import LibraryView from "../views/LibraryView.vue";
import SettingsView from "../views/SettingsView.vue";
import AccessView from "../views/AccessView.vue";
import JobsView from "../views/JobsView.vue";
import SetupView from "../views/SetupView.vue";
import LoginView from "../views/LoginView.vue";
import ShareView from "../views/ShareView.vue";
import MessageDetailView from "../views/MessageDetailView.vue";
import { api } from "../lib/api";

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/setup", component: SetupView, meta: { public: true } },
    { path: "/login", component: LoginView, meta: { public: true } },
    {
      path: "/s/:token",
      name: "share",
      component: ShareView,
      meta: { public: true },
    },
    {
      path: "/",
      component: AppLayout,
      children: [
        { path: "", component: ChatView },
        { path: "chat/:id", name: "chat", component: ChatView },
        { path: "message/:id", name: "message-detail", component: MessageDetailView },
        { path: "search", component: SearchView },
        { path: "library", component: LibraryView },
        { path: "settings", component: SettingsView },
        { path: "access", component: AccessView },
        { path: "jobs", component: JobsView },
      ],
    },
  ],
});

router.beforeEach(async (to) => {
  if (to.name === "share") return true;
  let me;
  try {
    me = await api.me();
  } catch {
    return true;
  }
  if (!me.onboarded) return to.path === "/setup" ? true : "/setup";
  if (to.path === "/setup") return "/";
  if (!me.username && !to.meta.public) return "/login";
  if (me.username && to.path === "/login") return "/";
  return true;
});

export default router;
