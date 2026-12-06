/** 纸页检测页内的轻量刷新总线：通用记录行的撤回动作也能通知抽检面板刷新。 */
import { ref } from 'vue'

export const samplingRevision = ref(0)

export function bumpSampling(): void {
  samplingRevision.value += 1
}
