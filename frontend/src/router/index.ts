import { createRouter, createWebHistory } from 'vue-router'

import AssociationsView from '@/views/AssociationsView.vue'
import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 关联依据明细必须在 /:moduleKey 之前，否则会被当成模块名。
    {
      path: '/relations/:moduleKey/:entryId',
      name: 'associations',
      component: AssociationsView,
      props: true,
    },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
