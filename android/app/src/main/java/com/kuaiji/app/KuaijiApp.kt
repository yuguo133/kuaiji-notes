package com.kuaiji.app

import android.app.Application
import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.data.NoteStore
import com.kuaiji.app.data.NotesDb
import com.kuaiji.app.ui.applyThemeMode

class KuaijiApp : Application() {
    lateinit var store: NoteStore
        private set

    override fun onCreate() {
        super.onCreate()
        AppSettings.init(this)
        applyThemeMode(AppSettings.uiTheme)
        store = NoteStore(NotesDb(this))
    }
}