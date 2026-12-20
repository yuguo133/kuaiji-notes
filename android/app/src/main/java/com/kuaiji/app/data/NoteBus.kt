package com.kuaiji.app.data

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** 笔记数据变更的全局广播：任何地方写库后调用 notifyChanged()，界面自动刷新。 */
object NoteBus {
    private val _version = MutableStateFlow(0)
    val version: StateFlow<Int> = _version

    fun notifyChanged() {
        _version.value = _version.value + 1
    }
}