"""Profile maintenance. Operations use the shell's background command executor."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QCheckBox,QPushButton,QFileDialog,
                               QMessageBox,QLabel)
from .components import muted


class MaintenanceDialog(QDialog):
    def __init__(self,shell):
        super().__init__(shell)
        self.shell=shell
        self.s=shell.services
        self.setWindowTitle(shell.tr("Хранилище и перенос данных","Storage and data transfer"))
        self.resize(540,480)
        layout=QVBoxLayout(self)
        self.status=muted("")
        actions=(
            ("Создать полную копию","Create full backup",self.backup),
            ("Восстановить полную копию","Restore full backup",self.restore),
            ("Проверить целостность","Check integrity",lambda:self.work(self.s.verify_storage)),
            ("Экспорт архива","Export archive",self.archive_export),
            ("Импорт архива","Import archive",self.archive_import),
            ("Импорт эталонов перков","Import perk references",lambda:self.pack(self.s.import_references)),
            ("Импорт изображений","Import artwork",lambda:self.pack(self.s.import_artwork)),
            ("Повторить экспорт CSV","Retry CSV export",lambda:self.work(lambda:shell.runtime.exports.request("csv"))),
            ("Повторить Google Sheets","Retry Google Sheets",lambda:self.work(lambda:shell.runtime.exports.request("google"))),
        )
        for ru,en,fn in actions:
            button=QPushButton(shell.tr(ru,en));button.clicked.connect(fn);layout.addWidget(button)
        layout.addStretch();layout.addWidget(self.status)
        done=QPushButton(shell.tr("Закрыть","Close"));done.clicked.connect(self.accept);layout.addWidget(done)

    def work(self,fn,after=None):
        def finished(value):
            if self.isVisible():self.status.setText(self.shell.tr("Готово","Done")+": "+str(value))
            if after:after(value)
        self.shell.run_command(fn,finished)

    def backup(self):
        path,_=QFileDialog.getSaveFileName(self,self.windowTitle(),"dbd-backup.sqlite","SQLite (*.sqlite)")
        if path:self.work(lambda:self.s.full_backup(path))

    def restore(self):
        path,_=QFileDialog.getOpenFileName(self,self.windowTitle(),"","SQLite (*.sqlite)")
        if path and QMessageBox.question(self,"DBD Tracker",self.shell.tr(
            "Заменить базу при следующем запуске? Перед заменой сохраняется резервная копия.",
            "Restore this database on next launch? A pre-restore backup will be kept."))==QMessageBox.StandardButton.Yes:
            def restart(_):
                self.accept()
                QMessageBox.information(self.shell,"DBD Tracker",self.shell.tr(
                    "Восстановление подготовлено. Запусти приложение снова.","Restore staged. Restart the application."))
                self.shell.exit_program()
            self.work(lambda:self.s.stage_restore(path),restart)

    def archive_export(self):
        dialog=QDialog(self);dialog.setWindowTitle(self.windowTitle());layout=QVBoxLayout(dialog)
        fields={}
        for key,ru,en in (("history","История","History"),("timeline","Хронология","Timeline"),
            ("players","Игроки","Players"),("settings","Настройки без секретов","Preferences without secrets"),
            ("layout","Расположение оверлеев","Overlay layout")):
            check=QCheckBox(self.shell.tr(ru,en));check.setChecked(key in ("history","timeline","players"));layout.addWidget(check);fields[key]=check
        save=QPushButton(self.shell.tr("Экспорт","Export"));save.clicked.connect(dialog.accept);layout.addWidget(save)
        if not dialog.exec():return
        groups={key for key,check in fields.items() if check.isChecked()}
        if groups&{"timeline","players"}:groups.add("history")
        if not groups:return
        path,_=QFileDialog.getSaveFileName(self,self.windowTitle(),"dbd-transfer.zip","ZIP (*.zip)")
        if path:self.work(lambda:self.s.export_archive(path,groups))

    def archive_import(self):
        path,_=QFileDialog.getOpenFileName(self,self.windowTitle(),"","ZIP (*.zip)")
        if path and QMessageBox.question(self,"DBD Tracker",self.shell.tr(
            "Объединить данные архива и применить включённые в него настройки?",
            "Merge archive data and apply any included preferences?"))==QMessageBox.StandardButton.Yes:
            def updated(result):
                self.shell.config_saved(result[1]);self.shell.refresh_current()
            self.work(lambda:self.s.import_archive(path),updated)

    def pack(self,fn):
        option=QMessageBox.question(self,"DBD Tracker",self.shell.tr(
            "Выбрать ZIP? Нет: папка с изображениями.","Choose ZIP? No: image directory."),
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No|QMessageBox.StandardButton.Cancel)
        if option==QMessageBox.StandardButton.Cancel:return
        if option==QMessageBox.StandardButton.Yes:path,_=QFileDialog.getOpenFileName(self,self.windowTitle(),"","ZIP (*.zip)")
        else:path=QFileDialog.getExistingDirectory(self,self.windowTitle())
        if path:self.work(lambda:fn(path),lambda _:self.shell.refresh_current())
