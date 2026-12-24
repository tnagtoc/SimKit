"""Translations for SimSchedules. Language is picked in Options, or follows the game."""
import os

from simkit_core import log, paths

LANGUAGES = [
    ('en', 'English'),
    ('ja', '日本語'),
    ('zh_cn', '简体中文'),
    ('zh_tw', '繁體中文'),
    ('ko', '한국어'),
    ('fr', 'Français'),
    ('de', 'Deutsch'),
    ('es', 'Español'),
    ('pt_br', 'Português (Brasil)'),
    ('ru', 'Русский'),
    ('it', 'Italiano'),
    ('pl', 'Polski'),
]
LANG_CODES = [c for c, _ in LANGUAGES]

EN = {
    'title': 'Sim Schedules',
    'ok': 'OK', 'back': 'Back', 'cancel': 'Cancel', 'add': 'Add', 'remove': 'Remove', 'keep': 'Keep',
    'delete': 'Delete', 'move': 'Move', 'yes': 'Yes', 'no': 'No',
    'task_sleep': 'Sleep', 'task_eat': 'Eat', 'task_shower': 'Shower', 'task_work': 'Work', 'task_homework': 'Homework',
    'act_sleep': 'go to sleep', 'act_eat': 'eat a meal', 'act_shower': 'take a shower',
    'act_work': 'work on their job', 'act_homework': 'do homework',
    'act_cooking': 'cook a meal', 'act_exercise': 'work out', 'act_recreation': 'have some fun', 'act_animals': 'take care of the animals',
    'desc_sleep': 'Sleep in the block; beds are assigned automatically and replaced if taken',
    'desc_eat': 'Eat food that is out, or grab a quick meal',
    'desc_shower': 'Take a shower; bathrooms are assigned and Sims take turns',
    'desc_work': 'Go to work or do career tasks; when those are done, practise promotion skills',
    'desc_homework': 'Do homework from their inventory',
    'day_sun': 'Sunday', 'day_mon': 'Monday', 'day_tue': 'Tuesday', 'day_wed': 'Wednesday',
    'day_thu': 'Thursday', 'day_fri': 'Friday', 'day_sat': 'Saturday',
    'days_everyday': 'Every day', 'days_weekdays': 'Weekdays', 'days_weekends': 'Weekends',
    'days_custom': 'Choose days...', 'days_weekdays_desc': 'Monday to Friday', 'days_weekends_desc': 'Saturday and Sunday',
    'aut_eating': 'Eating', 'aut_sleeping': 'Sleeping', 'aut_showering': 'Showering',
    'aut_cooking': 'Cooking', 'aut_working': 'Work', 'aut_homework': 'Homework',
    'aut_on_eating': 'ON: skips if hunger is high, may eat on their own after the block.',
    'aut_off_eating': 'OFF: must eat in the block, never on their own otherwise.',
    'aut_on_sleeping': 'ON: skips if energy is high, may sleep on their own when energy is low.',
    'aut_off_sleeping': 'OFF: must sleep in the block, never on their own otherwise.',
    'aut_on_showering': 'ON: skips if clean, may shower on their own.',
    'aut_off_showering': 'OFF: must shower in the block, never on their own otherwise.',
    'aut_on_cooking': 'ON: may cook on their own.',
    'aut_off_cooking': 'OFF: never cooks or grabs a quick meal on their own.',
    'aut_on_working': 'ON: work may be delayed or skipped.',
    'aut_off_working': 'OFF: must work in the block, never on their own otherwise.',
    'aut_on_homework': 'ON: homework may be delayed or skipped.',
    'aut_off_homework': 'OFF: must do homework in the block, never on their own otherwise.',
    'aut_carry': 'Allow autonomous activities to continue past their block',
    'aut_on_carry': 'The Sim will finish a forgotten activity on their own when free.',
    'aut_off_carry': 'A delayed autonomous activity is no longer reminded or pushed outside its block (the Sim may still choose it themselves).',
    'aut_required_carry': 'Allow required activities to continue past their block',
    'aut_on_required_carry': 'If the block ends while a required activity is unfinished, it is not interrupted (doing it autonomously outside the block stays forbidden).',
    'aut_off_required_carry': 'Required activities are forcibly stopped when their block ends.',
    'main_prompt': 'What would you like to do?',
    'main_schedules': 'Schedules ({})',
    'main_schedules_desc': 'Open the schedule',
    'main_create': 'Create a schedule',
    'main_create_desc': 'Create a new schedule',
    'main_activity_settings': 'Activity settings',
    'eat_at_table': 'Require Sims to eat at the dining table',
    'eat_at_table_desc': 'When on, Sims are required to eat at the dining table first and only eat elsewhere if there are not enough seats.',
    'sleep_in_bed': 'Require Sims to sleep in beds first',
    'main_status': 'What Sims are doing now',
    'main_status_desc': 'Each Sim here, their schedule and current task',
    'main_pause': 'Pause all schedules', 'main_resume': 'Resume schedules',
    'main_pause_desc': 'Activities are running', 'main_resume_desc': 'Activities are paused',
    'main_options': 'Options', 'main_options_desc': 'Menu shortcut, check frequency, language',
    'status_problem': 'Problem: {}', 'status_none': 'No Sim on this lot is in a schedule.',
    'status_free': '{} ({}): free time', 'status_line': '{} ({}): {} - {}{}', 'status_off_suffix': ', turned off',
    'create_prompt': 'Type a name for the new schedule.',
    'no_schedules': 'No schedules yet. Choose "Create a schedule".',
    'list_prompt': 'Pick a schedule.',
    'list_desc': '{} member(s), {} activit{}', 'list_tag_off': 'OFF',
    'sched_activities': 'Activities ({})', 'sched_activities_desc': 'Add or remove timed activities',
    'sched_members': 'Members ({})', 'sched_members_desc_empty': 'No Sims yet',
    'sched_autonomy': 'Autonomy', 'sched_autonomy_all_suggest': 'All activities: autonomous — the Sim still follows the schedule, but it is not forced: they may skip it or do it outside the block',
    'sched_autonomy_all_required': 'All activities: required — the Sim must follow the schedule and may not do it outside the block, e.g. no autonomous sleeping',
    'sched_autonomy_mixed': 'Autonomous: {} | Required: {}',
    'sched_rename': 'Rename', 'sched_rename_desc': 'Currently "{}"', 'sched_rename_prompt': 'Type a new name for "{}".',
    'sched_turn_off': 'Turn off', 'sched_turn_on': 'Turn on',
    'sched_turn_off_desc': 'Pauses its activities and autonomy limits', 'sched_turn_on_desc': 'It is off',
    'sched_delete': 'Delete schedule', 'sched_delete_desc': 'Removed from this schedule; other schedules are not affected',
    'sched_delete_confirm': 'Delete "{}"? Its {} member(s) will be removed from this schedule.',
    'blocks_title': '{}: activities (if two overlap, the higher one wins)',
    'block_add': '+ Add an activity', 'block_add_desc': 'Pick what, when and which days',
    'block_label': '{}: {} - {}', 'block_remove_desc': '{} - choose to remove',
    'block_broken': 'Broken activity #{}', 'block_remove_confirm': 'Remove this activity?',
    'add_task_prompt': 'What should they do?', 'add_start_prompt': 'Start time?',
    'add_end_prompt': 'End time? (start: {})', 'add_end_desc': '{:g} hour{}{}', 'add_end_next_day': ', ends next day',
    'add_days_prompt': 'Which days?', 'add_custom_days_prompt': 'Tick the days.',
    'add_overlap': '\n\nThis overlaps: {}.\nWhere they overlap, the earlier one wins.',
    'members_add': '+ Add Sims', 'members_add_desc': 'A Sim can be in several schedules',
    'members_remove_desc': 'Choose to remove from this schedule',
    'members_remove_confirm': 'Remove {} from "{}"?',
    'add_members_prompt': 'Pick Sims to add to "{}".',
    'move_confirm': 'A Sim can only be in one schedule. Move these Sims to "{}"?\n{}',
    'move_line': '{} (now in "{}")',
    'autonomy_picker_text': 'Selected = autonomy ON: the Sim may follow the schedule depending on their state. Off = the Sim must do the scheduled activity and will not do it autonomously outside the block (e.g. will not sleep on their own even when tired).',
    'options_title': 'Options', 'options_hotkey': 'Menu shortcut: {}', 'options_hotkey_desc': 'Choose a different key',
    'options_every': 'Check schedules every {} Sim minute{}',
    'options_every_desc': 'Lower = Sims react sooner (1 is best for shower lines)',
    'options_language': 'Language: {}', 'options_language_desc': 'Change the mod language',
    'language_title': 'Which language?', 'language_auto': 'Same as the game',
    'hotkey_title': 'Which keys open this window?', 'hotkey_in_use': 'In use now',
    'every_title': 'How often should schedules be checked?', 'every_item': 'Every {} Sim minute{}',
    'notif_title': 'Sim Schedules', 'notif_start': 'According to "{}", it\'s time to {}!',
    'pie_label': 'Sim Schedules...',
}

ZH_CN = {
    'title': 'Sim Schedules', 'ok': '确定', 'back': '返回', 'cancel': '取消', 'add': '添加', 'remove': '移除',
    'keep': '保留', 'delete': '删除', 'move': '移动', 'yes': '是', 'no': '否',
    'task_sleep': '睡觉', 'task_eat': '吃饭', 'task_shower': '洗澡', 'task_work': '工作', 'task_homework': '作业',
    'act_sleep': '睡觉', 'act_eat': '吃饭', 'act_shower': '洗澡', 'act_work': '工作', 'act_homework': '做作业',
    'act_cooking': '做饭', 'act_exercise': '健身', 'act_recreation': '休闲娱乐', 'act_animals': '照顾动物',
    'desc_sleep': '在时段内睡觉；自动分配床位并替补', 'desc_eat': '吃现成的食物，或从冰箱拿速食',
    'desc_shower': '洗一次澡；分配浴室并轮流洗澡', 'desc_work': '上班或完成职业任务，完成后练习晋升技能',
    'desc_homework': '用背包里的作业本写作业',
    'day_sun': '周日', 'day_mon': '周一', 'day_tue': '周二', 'day_wed': '周三', 'day_thu': '周四', 'day_fri': '周五', 'day_sat': '周六',
    'days_everyday': '每天', 'days_weekdays': '工作日', 'days_weekends': '周末', 'days_custom': '选择星期...',
    'days_weekdays_desc': '周一到周五', 'days_weekends_desc': '周六和周日',
    'aut_eating': '吃饭', 'aut_sleeping': '睡觉', 'aut_showering': '洗澡', 'aut_cooking': '做饭', 'aut_working': '工作', 'aut_homework': '作业',
    'aut_on_eating': '开：饱食度高会跳过，时段后可以自主吃饭。',
    'aut_off_eating': '关：必须在时段内吃，其余时间禁止自主吃饭。',
    'aut_on_sleeping': '开：精力高会跳过，市民精力低可以自主睡觉。',
    'aut_off_sleeping': '关：必须在时段内睡觉，其余时间禁止自主睡觉。',
    'aut_on_showering': '开：干净会跳过，市民可以自主洗澡。',
    'aut_off_showering': '关：必须在时段内洗，其余时间禁止自主洗澡。',
    'aut_on_cooking': '开：可自主做饭。',
    'aut_off_cooking': '关：禁止自主做饭或拿速食。',
    'aut_on_working': '开：工作可能会被延后或跳过。',
    'aut_off_working': '关：必须在时段内工作，其余时间禁止自主工作。',
    'aut_on_homework': '开：作业可能会被延后或跳过。',
    'aut_off_homework': '关：必须在时段内写作业，其余时间禁止自主写。',
    'aut_carry': '允许开启自主的活动延续到活动时间段外',
    'aut_on_carry': '模拟市民会在空闲时主动完成遗忘的活动。',
    'aut_off_carry': '如果自主活动因为某种原因被拖延到了时段外，模组不会在主动提醒模拟市民完成被拖延的活动（并不影响市民自己选择活动，只是不会主动的去让模拟市民去做）。',
    'aut_required_carry': '允许关闭自主的活动延续到活动时间段外',
    'aut_on_required_carry': '如果时间段结束，强制活动还没做完，不会强制中断（仍然不允许市民在时段外自主进行该活动）。',
    'aut_off_required_carry': '强制活动会在活动时间段结束时强制中断。',
    'main_prompt': '你想做什么？', 'main_schedules': '日程 ({})', 'main_schedules_desc': '打开日程表',
    'main_create': '创建日程', 'main_create_desc': '新增日程表',
    'main_activity_settings': '活动设置',
    'eat_at_table': '要求市民在餐桌吃饭',
    'eat_at_table_desc': '打开即要求市民优先在餐桌吃饭，位置不够才可以去其他地方吃',
    'sleep_in_bed': '要求市民优先在床上睡觉',
    'main_status': '模拟市民现在在做什么', 'main_status_desc': '每个模拟市民的日程和当前任务',
    'main_pause': '暂停全部日程', 'main_resume': '恢复日程', 'main_pause_desc': '活动正在运行', 'main_resume_desc': '活动已暂停',
    'main_options': '选项', 'main_options_desc': '快捷键、检查频率、语言',
    'status_problem': '问题：{}', 'status_none': '此地块没有模拟市民在日程中。',
    'status_free': '{} ({}): 空闲', 'status_line': '{} ({}): {} - {}{}', 'status_off_suffix': '，已关闭',
    'create_prompt': '输入新日程的名称。', 'no_schedules': '还没有日程。选择“创建日程”。', 'list_prompt': '选择一个日程。',
    'list_desc': '{} 名成员，{} 个活动', 'list_tag_off': '关闭',
    'sched_activities': '活动 ({})', 'sched_activities_desc': '添加或删除定时活动',
    'sched_members': '成员 ({})', 'sched_members_desc_empty': '还没有模拟市民',
    'sched_autonomy': '自主权', 'sched_autonomy_all_suggest': '全部活动：自主，市民仍会遵循日程表生活，但这并不强制，不会阻止市民不活动或在时段外进行该活动',
    'sched_autonomy_all_required': '全部活动：强制，市民必须遵循日程表，并且不可以在时段外进行该活动，例如禁止市民自主睡眠',
    'sched_autonomy_mixed': '自主：{} | 强制：{}',
    'sched_rename': '重命名', 'sched_rename_desc': '当前为“{}”', 'sched_rename_prompt': '输入“{}”的新名称。',
    'sched_turn_off': '关闭', 'sched_turn_on': '开启', 'sched_turn_off_desc': '暂停活动与自主限制', 'sched_turn_on_desc': '已关闭',
    'sched_delete': '删除日程', 'sched_delete_desc': '成员从此日程移除；其他不受影响',
    'sched_delete_confirm': '删除“{}”？其 {} 名成员将从此日程移除。',
    'blocks_title': '{}：活动（重叠时排在前面的优先）', 'block_add': '+ 新增活动', 'block_add_desc': '选择内容、时间和星期',
    'block_label': '{}：{} - {}', 'block_remove_desc': '{} - 点击移除', 'block_broken': '损坏的活动 #{}',
    'block_remove_confirm': '移除此活动？', 'add_task_prompt': '要做什么？', 'add_start_prompt': '开始时间？',
    'add_end_prompt': '结束时间？（开始：{}）', 'add_end_desc': '{:g} 小时{}', 'add_end_next_day': '，次日结束',
    'add_days_prompt': '哪些天？', 'add_custom_days_prompt': '勾选星期。',
    'add_overlap': '\n\n与以下重叠：{}。\n重叠部分以排在前面的为准。',
    'members_add': '+ 添加市民', 'members_add_desc': '一个模拟市民可以属于多个日程',
    'members_remove_desc': '点击移出此日程', 'members_remove_confirm': '把 {} 移出“{}”？',
    'add_members_prompt': '选择要加入“{}”的模拟市民。',
    'move_confirm': '一个模拟市民只能属于一个日程。把这些市民移到“{}”？\n{}', 'move_line': '{}（现在在“{}”）',
    'autonomy_picker_text': '选中即代表打开自主权，市民可以根据自己的状态选择是否遵循日程表；关闭即代表市民将强制完成日程表的活动，并且在时段外不会自主活动，例如不会自主睡觉，即使已经很困。',
    'options_title': '选项', 'options_hotkey': '菜单快捷键：{}', 'options_hotkey_desc': '选择其他按键',
    'options_every': '每 {} 游戏分钟检查一次日程', 'options_every_desc': '越小反应越快（浴室排队建议 1）',
    'options_language': '语言：{}', 'options_language_desc': '切换模组语言', 'language_title': '选择语言？',
    'language_auto': '跟随游戏', 'hotkey_title': '用哪些键打开窗口？', 'hotkey_in_use': '当前使用',
    'every_title': '多久检查一次日程？', 'every_item': '每 {} 游戏分钟{}',
    'notif_title': 'Sim Schedules', 'notif_start': '根据“{}”，现在该{}了！', 'pie_label': 'Sim Schedules...',
}

ZH_TW = {
    'title': 'Sim Schedules', 'ok': '確定', 'back': '返回', 'cancel': '取消', 'add': '新增', 'remove': '移除',
    'keep': '保留', 'delete': '刪除', 'move': '移動', 'yes': '是', 'no': '否',
    'task_sleep': '睡覺', 'task_eat': '吃飯', 'task_shower': '洗澡', 'task_work': '工作', 'task_homework': '作業',
    'act_sleep': '睡覺', 'act_eat': '吃飯', 'act_shower': '洗澡', 'act_work': '工作', 'act_homework': '寫作業',
    'act_cooking': '做飯', 'act_exercise': '健身', 'act_recreation': '休閒娛樂', 'act_animals': '照顧動物',
    'desc_sleep': '在時段內睡覺；自動分配床位並替補', 'desc_eat': '吃現成的食物，或從冰箱拿速食',
    'desc_shower': '洗一次澡；分配浴室並輪流洗澡', 'desc_work': '上班或完成職業任務，完成後練習晉升技能',
    'desc_homework': '用背包裡的作業本寫作業',
    'day_sun': '週日', 'day_mon': '週一', 'day_tue': '週二', 'day_wed': '週三', 'day_thu': '週四', 'day_fri': '週五', 'day_sat': '週六',
    'days_everyday': '每天', 'days_weekdays': '平日', 'days_weekends': '週末', 'days_custom': '選擇星期...',
    'days_weekdays_desc': '週一到週五', 'days_weekends_desc': '週六和週日',
    'aut_eating': '吃飯', 'aut_sleeping': '睡覺', 'aut_showering': '洗澡', 'aut_cooking': '做飯', 'aut_working': '工作', 'aut_homework': '作業',
    'aut_on_eating': '開：飽食度高會跳過，時段後可以自主吃飯。',
    'aut_off_eating': '關：必須在時段內吃，其餘時間禁止自主吃飯。',
    'aut_on_sleeping': '開：精力高會跳過，市民精力低可以自主睡覺。',
    'aut_off_sleeping': '關：必須在時段內睡覺，其餘時間禁止自主睡覺。',
    'aut_on_showering': '開：乾淨會跳過，市民可以自主洗澡。',
    'aut_off_showering': '關：必須在時段內洗，其餘時間禁止自主洗澡。',
    'aut_on_cooking': '開：可自主做飯。',
    'aut_off_cooking': '關：禁止自主做飯或拿速食。',
    'aut_on_working': '開：工作可能會被延後或跳過。',
    'aut_off_working': '關：必須在時段內工作，其餘時間禁止自主工作。',
    'aut_on_homework': '開：作業可能會被延後或跳過。',
    'aut_off_homework': '關：必須在時段內寫作業，其餘時間禁止自主寫。',
    'aut_carry': '允許開啟自主的活動延續到活動時間段外',
    'aut_on_carry': '模擬市民會在空閒時主動完成遺忘的活動。',
    'aut_off_carry': '如果自主活動因為某種原因被拖延到了時段外，模組不會在主動提醒模擬市民完成被拖延的活動（並不影響市民自己選擇活動，只是不會主動的去讓模擬市民去做）。',
    'aut_required_carry': '允許關閉自主的活動延續到活動時間段外',
    'aut_on_required_carry': '如果時段結束，強制活動還沒做完，不會強制中斷（仍然不允許市民在時段外自主進行該活動）。',
    'aut_off_required_carry': '強制活動會在活動時間段結束時強制中斷。',
    'main_prompt': '你想做什麼？', 'main_schedules': '日程 ({})', 'main_schedules_desc': '打開日程表',
    'main_create': '建立日程', 'main_create_desc': '新增日程表',
    'main_activity_settings': '活動設定',
    'eat_at_table': '要求市民在餐桌吃飯',
    'eat_at_table_desc': '打開即要求市民優先於餐桌吃飯，位置不夠才可以去其他地方吃',
    'sleep_in_bed': '要求市民優先在床上睡覺',
    'main_status': '模擬市民現在在做什麼', 'main_status_desc': '每個模擬市民的日程和目前任務',
    'main_pause': '暫停全部日程', 'main_resume': '恢復日程', 'main_pause_desc': '活動正在執行', 'main_resume_desc': '活動已暫停',
    'main_options': '選項', 'main_options_desc': '快捷鍵、檢查頻率、語言',
    'status_problem': '問題：{}', 'status_none': '此地塊沒有模擬市民在日程中。',
    'status_free': '{} ({}): 空閒', 'status_line': '{} ({}): {} - {}{}', 'status_off_suffix': '，已關閉',
    'create_prompt': '輸入新日程的名稱。', 'no_schedules': '還沒有日程。選擇「建立日程」。', 'list_prompt': '選擇一個日程。',
    'list_desc': '{} 名成員，{} 個活動', 'list_tag_off': '關閉',
    'sched_activities': '活動 ({})', 'sched_activities_desc': '新增或刪除定時活動',
    'sched_members': '成員 ({})', 'sched_members_desc_empty': '還沒有模擬市民',
    'sched_autonomy': '自主權', 'sched_autonomy_all_suggest': '全部活動：自主，市民仍會遵循日程表生活，但這並不強制，不會阻止市民不活動或在時段外進行該活動',
    'sched_autonomy_all_required': '全部活動：強制，市民必須遵循日程表，並且不可以在時段外進行該活動，例如禁止市民自主睡眠',
    'sched_autonomy_mixed': '自主：{} | 強制：{}',
    'sched_rename': '重新命名', 'sched_rename_desc': '目前為「{}」', 'sched_rename_prompt': '輸入「{}」的新名稱。',
    'sched_turn_off': '關閉', 'sched_turn_on': '開啟', 'sched_turn_off_desc': '暫停活動與自主限制', 'sched_turn_on_desc': '已關閉',
    'sched_delete': '刪除日程', 'sched_delete_desc': '成員從此日程移除；其他不受影響',
    'sched_delete_confirm': '刪除「{}」？其 {} 名成員將從此日程移除。',
    'blocks_title': '{}：活動（重疊時排在前面的優先）', 'block_add': '+ 新增活動', 'block_add_desc': '選擇內容、時間和星期',
    'block_label': '{}：{} - {}', 'block_remove_desc': '{} - 點擊移除', 'block_broken': '損壞的活動 #{}',
    'block_remove_confirm': '移除此活動？', 'add_task_prompt': '要做什麼？', 'add_start_prompt': '開始時間？',
    'add_end_prompt': '結束時間？（開始：{}）', 'add_end_desc': '{:g} 小時{}', 'add_end_next_day': '，次日結束',
    'add_days_prompt': '哪些天？', 'add_custom_days_prompt': '勾選星期。',
    'add_overlap': '\n\n與以下重疊：{}。\n重疊部分以排在前面的為準。',
    'members_add': '+ 新增市民', 'members_add_desc': '一個模擬市民可以屬於多個日程',
    'members_remove_desc': '點擊移出此日程', 'members_remove_confirm': '把 {} 移出「{}」？',
    'add_members_prompt': '選擇要加入「{}」的模擬市民。',
    'move_confirm': '一個模擬市民只能屬於一個日程。把這些市民移到「{}」？\n{}', 'move_line': '{}（現在在「{}」）',
    'autonomy_picker_text': '選中即代表打開自主權，市民可以根據自己的狀態選擇是否遵循日程表；關閉即代表市民將強制完成日程表的活動，並且在時段外不會自主活動，例如不會自主睡覺，即使已經很睏。',
    'options_title': '選項', 'options_hotkey': '選單快捷鍵：{}', 'options_hotkey_desc': '選擇其他按鍵',
    'options_every': '每 {} 遊戲分鐘檢查一次日程', 'options_every_desc': '越小反應越快（浴室排隊建議 1）',
    'options_language': '語言：{}', 'options_language_desc': '切換模組語言', 'language_title': '選擇語言？',
    'language_auto': '跟隨遊戲', 'hotkey_title': '用哪些鍵打開視窗？', 'hotkey_in_use': '目前使用',
    'every_title': '多久檢查一次日程？', 'every_item': '每 {} 遊戲分鐘{}',
    'notif_title': 'Sim Schedules', 'notif_start': '根據「{}」，現在該{}了！', 'pie_label': 'Sim Schedules...',
}

JA = {
    'title': 'Sim Schedules', 'ok': 'OK', 'back': '戻る', 'cancel': 'キャンセル', 'add': '追加', 'remove': '削除',
    'keep': '残す', 'delete': '削除', 'move': '移動', 'yes': 'はい', 'no': 'いいえ',
    'task_sleep': '睡眠', 'task_eat': '食事', 'task_shower': 'シャワー', 'task_work': '仕事', 'task_homework': '宿題',
    'act_sleep': '寝る', 'act_eat': '食事をする', 'act_shower': 'シャワーを浴びる', 'act_work': '仕事をする', 'act_homework': '宿題をする',
    'act_cooking': '料理する', 'act_exercise': '運動する', 'act_recreation': '楽しむ', 'act_animals': '動物の世話をする',
    'aut_eating': '食事', 'aut_sleeping': '睡眠', 'aut_showering': 'シャワー', 'aut_cooking': '料理', 'aut_working': '仕事', 'aut_homework': '宿題',
    'main_prompt': '何をしますか？', 'main_schedules': 'スケジュール ({})', 'main_schedules_desc': 'スケジュールを開いて活動とメンバーを変更',
    'main_create': 'スケジュールを作成', 'main_create_desc': '新しいスケジュールを作り、活動とメンバーを追加',
    'main_status': 'シムの現在の行動', 'main_status_desc': '各シムのスケジュールと現在のタスク',
    'main_pause': 'すべて一時停止', 'main_resume': '再開', 'main_pause_desc': '活動は実行中', 'main_resume_desc': '活動は一時停止中',
    'main_options': 'オプション', 'main_options_desc': 'ショートカット、確認間隔、言語',
    'list_prompt': 'スケジュールを選択。', 'create_prompt': '新しいスケジュール名を入力。',
    'no_schedules': 'スケジュールがありません。「スケジュールを作成」を選んでください。',
    'black': 'ブラック',
    'sched_activities': '活動 ({})', 'sched_activities_desc': '定時活動を追加・削除',
    'sched_members': 'メンバー ({})', 'sched_members_desc_empty': 'シムがいません',
    'sched_autonomy': '自律性', 'sched_autonomy_all_suggest': '全活動：提案（シムが判断）',
    'sched_autonomy_all_required': '全活動：必須（必ず従う）', 'sched_autonomy_mixed': '提案：{} | 必須：{}',
    'sched_rename': '名前を変更', 'sched_turn_off': 'オフにする', 'sched_turn_on': 'オンにする',
    'sched_delete': 'スケジュールを削除', 'block_add': '+ 活動を追加', 'block_add_desc': '内容・時間・曜日を選択',
    'options_title': 'オプション', 'options_hotkey': 'メニューショートカット：{}', 'options_every': '{} シム分ごとに確認',
    'options_language': '言語：{}', 'options_language_desc': 'MOD の文字', 'language_title': '言語を選択', 'language_auto': 'ゲームに合わせる',
    'notif_title': 'Sim Schedules', 'notif_start': '「{}」によると、そろそろ{}時間です！', 'pie_label': 'Sim Schedules...',
}

KO = {
    'title': 'Sim Schedules', 'ok': '확인', 'back': '뒤로', 'cancel': '취소', 'add': '추가', 'remove': '제거',
    'keep': '유지', 'delete': '삭제', 'move': '이동', 'yes': '예', 'no': '아니요',
    'task_sleep': '수면', 'task_eat': '식사', 'task_shower': '샤워', 'task_work': '일', 'task_homework': '숙제',
    'act_sleep': '자기', 'act_eat': '식사하기', 'act_shower': '샤워하기', 'act_work': '일하기', 'act_homework': '숙제하기',
    'act_cooking': '요리하기', 'act_exercise': '운동하기', 'act_recreation': '여가 즐기기', 'act_animals': '동물 돌보기',
    'aut_eating': '식사', 'aut_sleeping': '수면', 'aut_showering': '샤워', 'aut_cooking': '요리', 'aut_working': '일', 'aut_homework': '숙제',
    'main_prompt': '무엇을 하시겠어요?', 'main_schedules': '스케줄 ({})', 'main_schedules_desc': '스케줄을 열어 활동과 구성원 변경',
    'main_create': '스케줄 만들기', 'main_create_desc': '새 스케줄을 만든 뒤 활동과 구성원 추가',
    'main_status': '심들의 현재 행동', 'main_status_desc': '각 심의 스케줄과 현재 작업',
    'main_pause': '모든 스케줄 일시정지', 'main_resume': '스케줄 재개', 'main_pause_desc': '활동 실행 중', 'main_resume_desc': '활동 일시정지됨',
    'main_options': '옵션', 'main_options_desc': '단축키, 확인 주기, 언어',
    'list_prompt': '스케줄을 선택하세요.', 'create_prompt': '새 스케줄 이름을 입력하세요.',
    'no_schedules': '스케줄이 없습니다. "스케줄 만들기"를 선택하세요.',
    'sched_activities': '활동 ({})', 'sched_activities_desc': '정해진 활동 추가/제거',
    'sched_members': '구성원 ({})', 'sched_members_desc_empty': '아직 심이 없습니다',
    'sched_autonomy': '자율성', 'sched_autonomy_all_suggest': '모든 활동: 제안 (심이 결정)',
    'sched_autonomy_all_required': '모든 활동: 필수 (반드시 수행)', 'sched_autonomy_mixed': '제안: {} | 필수: {}',
    'sched_rename': '이름 변경', 'sched_turn_off': '끄기', 'sched_turn_on': '켜기',
    'sched_delete': '스케줄 삭제', 'block_add': '+ 활동 추가', 'block_add_desc': '내용, 시간, 요일 선택',
    'options_title': '옵션', 'options_hotkey': '메뉴 단축키: {}', 'options_every': '{} 심 분마다 확인',
    'options_language': '언어: {}', 'options_language_desc': '모드 자체 텍스트', 'language_title': '언어 선택', 'language_auto': '게임과 동일',
    'notif_title': 'Sim Schedules', 'notif_start': '"{0}"에 따르면 지금 {1} 할 시간입니다!', 'pie_label': 'Sim Schedules...',
}

# Core strings for the remaining languages (anything missing falls back to English).
FR = {
    'title': 'Sim Schedules', 'ok': 'OK', 'back': 'Retour', 'cancel': 'Annuler', 'add': 'Ajouter', 'remove': 'Retirer',
    'keep': 'Garder', 'delete': 'Supprimer', 'move': 'Déplacer', 'yes': 'Oui', 'no': 'Non',
    'task_sleep': 'Dormir', 'task_eat': 'Manger', 'task_shower': 'Douche', 'task_work': 'Travail', 'task_homework': 'Devoirs',
    'act_sleep': 'aller dormir', 'act_eat': 'manger', 'act_shower': 'prendre une douche', 'act_work': 'travailler', 'act_homework': 'faire les devoirs',
    'act_cooking': 'cuisiner', 'act_exercise': "faire de l'exercice", 'act_recreation': 'se divertir', 'act_animals': "s'occuper des animaux",
    'aut_eating': 'Manger', 'aut_sleeping': 'Dormir', 'aut_showering': 'Douche', 'aut_cooking': 'Cuisiner', 'aut_working': 'Travail', 'aut_homework': 'Devoirs',
    'main_prompt': 'Que voulez-vous faire ?', 'main_schedules': 'Programmes ({})', 'main_create': 'Créer un programme',
    'main_status': 'Activité actuelle des Sims', 'main_pause': 'Tout mettre en pause', 'main_resume': 'Reprendre',
    'main_options': 'Options', 'list_prompt': 'Choisir un programme.', 'create_prompt': 'Nom du nouveau programme.',
    'no_schedules': 'Aucun programme. Choisissez « Créer un programme ».',
    'sched_activities': 'Activités ({})', 'sched_members': 'Membres ({})', 'sched_autonomy': 'Autonomie',
    'sched_rename': 'Renommer', 'sched_turn_off': 'Désactiver', 'sched_turn_on': 'Activer', 'sched_delete': 'Supprimer le programme',
    'block_add': '+ Ajouter une activité', 'options_title': 'Options', 'options_language': 'Langue : {}',
    'language_title': 'Quelle langue ?', 'language_auto': 'Comme le jeu',
    'notif_title': 'Sim Schedules', 'notif_start': 'Selon « {} », il est temps de {} !', 'pie_label': 'Sim Schedules...',
}
DE = {
    'title': 'Sim Schedules', 'ok': 'OK', 'back': 'Zurück', 'cancel': 'Abbrechen', 'add': 'Hinzufügen', 'remove': 'Entfernen',
    'keep': 'Behalten', 'delete': 'Löschen', 'move': 'Verschieben', 'yes': 'Ja', 'no': 'Nein',
    'task_sleep': 'Schlafen', 'task_eat': 'Essen', 'task_shower': 'Duschen', 'task_work': 'Arbeit', 'task_homework': 'Hausaufgaben',
    'act_sleep': 'schlafen gehen', 'act_eat': 'essen', 'act_shower': 'duschen', 'act_work': 'arbeiten', 'act_homework': 'Hausaufgaben machen',
    'act_cooking': 'kochen', 'act_exercise': 'trainieren', 'act_recreation': 'Spaß haben', 'act_animals': 'sich um die Tiere kümmern',
    'aut_eating': 'Essen', 'aut_sleeping': 'Schlafen', 'aut_showering': 'Duschen', 'aut_cooking': 'Kochen', 'aut_working': 'Arbeit', 'aut_homework': 'Hausaufgaben',
    'main_prompt': 'Was möchtest du tun?', 'main_schedules': 'Zeitpläne ({})', 'main_create': 'Zeitplan erstellen',
    'main_status': 'Was Sims gerade tun', 'main_pause': 'Alle pausieren', 'main_resume': 'Fortsetzen',
    'main_options': 'Optionen', 'list_prompt': 'Zeitplan wählen.', 'create_prompt': 'Name des neuen Zeitplans.',
    'no_schedules': 'Noch keine Zeitpläne. Wähle „Zeitplan erstellen“.',
    'sched_activities': 'Aktivitäten ({})', 'sched_members': 'Mitglieder ({})', 'sched_autonomy': 'Autonomie',
    'sched_rename': 'Umbenennen', 'sched_turn_off': 'Ausschalten', 'sched_turn_on': 'Einschalten', 'sched_delete': 'Zeitplan löschen',
    'block_add': '+ Aktivität hinzufügen', 'options_title': 'Optionen', 'options_language': 'Sprache: {}',
    'language_title': 'Welche Sprache?', 'language_auto': 'Wie das Spiel',
    'notif_title': 'Sim Schedules', 'notif_start': 'Laut „{}“ ist es Zeit, {}!', 'pie_label': 'Sim Schedules...',
}
ES = {
    'title': 'Sim Schedules', 'ok': 'OK', 'back': 'Atrás', 'cancel': 'Cancelar', 'add': 'Añadir', 'remove': 'Quitar',
    'keep': 'Mantener', 'delete': 'Eliminar', 'move': 'Mover', 'yes': 'Sí', 'no': 'No',
    'task_sleep': 'Dormir', 'task_eat': 'Comer', 'task_shower': 'Ducha', 'task_work': 'Trabajo', 'task_homework': 'Deberes',
    'act_sleep': 'ir a dormir', 'act_eat': 'comer', 'act_shower': 'ducharse', 'act_work': 'trabajar', 'act_homework': 'hacer los deberes',
    'act_cooking': 'cocinar', 'act_exercise': 'hacer ejercicio', 'act_recreation': 'divertirse', 'act_animals': 'cuidar de los animales',
    'aut_eating': 'Comer', 'aut_sleeping': 'Dormir', 'aut_showering': 'Ducha', 'aut_cooking': 'Cocinar', 'aut_working': 'Trabajo', 'aut_homework': 'Deberes',
    'main_prompt': '¿Qué quieres hacer?', 'main_schedules': 'Horarios ({})', 'main_create': 'Crear un horario',
    'main_status': 'Qué hacen los Sims ahora', 'main_pause': 'Pausar todos', 'main_resume': 'Reanudar',
    'main_options': 'Opciones', 'list_prompt': 'Elige un horario.', 'create_prompt': 'Nombre del nuevo horario.',
    'no_schedules': 'Aún no hay horarios. Elige «Crear un horario».',
    'sched_activities': 'Actividades ({})', 'sched_members': 'Miembros ({})', 'sched_autonomy': 'Autonomía',
    'sched_rename': 'Renombrar', 'sched_turn_off': 'Desactivar', 'sched_turn_on': 'Activar', 'sched_delete': 'Eliminar horario',
    'block_add': '+ Añadir actividad', 'options_title': 'Opciones', 'options_language': 'Idioma: {}',
    'language_title': '¿Qué idioma?', 'language_auto': 'Igual que el juego',
    'notif_title': 'Sim Schedules', 'notif_start': 'Según «{}», ¡es hora de {}!', 'pie_label': 'Sim Schedules...',
}
PT = {
    'title': 'Sim Schedules', 'ok': 'OK', 'back': 'Voltar', 'cancel': 'Cancelar', 'add': 'Adicionar', 'remove': 'Remover',
    'keep': 'Manter', 'delete': 'Excluir', 'move': 'Mover', 'yes': 'Sim', 'no': 'Não',
    'task_sleep': 'Dormir', 'task_eat': 'Comer', 'task_shower': 'Banho', 'task_work': 'Trabalho', 'task_homework': 'Dever de casa',
    'act_sleep': 'dormir', 'act_eat': 'comer', 'act_shower': 'tomar banho', 'act_work': 'trabalhar', 'act_homework': 'fazer o dever',
    'act_cooking': 'cozinhar', 'act_exercise': 'se exercitar', 'act_recreation': 'se divertir', 'act_animals': 'cuidar dos animais',
    'aut_eating': 'Comer', 'aut_sleeping': 'Dormir', 'aut_showering': 'Banho', 'aut_cooking': 'Cozinhar', 'aut_working': 'Trabalho', 'aut_homework': 'Dever',
    'main_prompt': 'O que você quer fazer?', 'main_schedules': 'Rotinas ({})', 'main_create': 'Criar uma rotina',
    'main_status': 'O que os Sims estão fazendo', 'main_pause': 'Pausar todas', 'main_resume': 'Retomar',
    'main_options': 'Opções', 'list_prompt': 'Escolha uma rotina.', 'create_prompt': 'Nome da nova rotina.',
    'no_schedules': 'Nenhuma rotina ainda. Escolha "Criar uma rotina".',
    'sched_activities': 'Atividades ({})', 'sched_members': 'Membros ({})', 'sched_autonomy': 'Autonomia',
    'sched_rename': 'Renomear', 'sched_turn_off': 'Desligar', 'sched_turn_on': 'Ligar', 'sched_delete': 'Excluir rotina',
    'block_add': '+ Adicionar atividade', 'options_title': 'Opções', 'options_language': 'Idioma: {}',
    'language_title': 'Qual idioma?', 'language_auto': 'Igual ao jogo',
    'notif_title': 'Sim Schedules', 'notif_start': 'Segundo "{}", é hora de {}!', 'pie_label': 'Sim Schedules...',
}
RU = {
    'title': 'Sim Schedules', 'ok': 'ОК', 'back': 'Назад', 'cancel': 'Отмена', 'add': 'Добавить', 'remove': 'Убрать',
    'keep': 'Оставить', 'delete': 'Удалить', 'move': 'Перенести', 'yes': 'Да', 'no': 'Нет',
    'task_sleep': 'Сон', 'task_eat': 'Еда', 'task_shower': 'Душ', 'task_work': 'Работа', 'task_homework': 'Домашка',
    'act_sleep': 'лечь спать', 'act_eat': 'поесть', 'act_shower': 'принять душ', 'act_work': 'поработать', 'act_homework': 'сделать уроки',
    'act_cooking': 'приготовить еду', 'act_exercise': 'потренироваться', 'act_recreation': 'развлечься', 'act_animals': 'позаботиться о животных',
    'aut_eating': 'Еда', 'aut_sleeping': 'Сон', 'aut_showering': 'Душ', 'aut_cooking': 'Готовка', 'aut_working': 'Работа', 'aut_homework': 'Домашка',
    'main_prompt': 'Что вы хотите сделать?', 'main_schedules': 'Расписания ({})', 'main_create': 'Создать расписание',
    'main_status': 'Чем заняты симы', 'main_pause': 'Приостановить все', 'main_resume': 'Продолжить',
    'main_options': 'Настройки', 'list_prompt': 'Выберите расписание.', 'create_prompt': 'Название нового расписания.',
    'no_schedules': 'Расписаний пока нет. Выберите «Создать расписание».',
    'sched_activities': 'Занятия ({})', 'sched_members': 'Участники ({})', 'sched_autonomy': 'Автономия',
    'sched_rename': 'Переименовать', 'sched_turn_off': 'Выключить', 'sched_turn_on': 'Включить', 'sched_delete': 'Удалить расписание',
    'block_add': '+ Добавить занятие', 'options_title': 'Настройки', 'options_language': 'Язык: {}',
    'language_title': 'Какой язык?', 'language_auto': 'Как в игре',
    'notif_title': 'Sim Schedules', 'notif_start': 'Согласно «{}», пора {}!', 'pie_label': 'Sim Schedules...',
}
IT = {
    'title': 'Sim Schedules', 'ok': 'OK', 'back': 'Indietro', 'cancel': 'Annulla', 'add': 'Aggiungi', 'remove': 'Rimuovi',
    'keep': 'Mantieni', 'delete': 'Elimina', 'move': 'Sposta', 'yes': 'Sì', 'no': 'No',
    'task_sleep': 'Dormire', 'task_eat': 'Mangiare', 'task_shower': 'Doccia', 'task_work': 'Lavoro', 'task_homework': 'Compiti',
    'act_sleep': 'andare a dormire', 'act_eat': 'mangiare', 'act_shower': 'fare la doccia', 'act_work': 'lavorare', 'act_homework': 'fare i compiti',
    'act_cooking': 'cucinare', 'act_exercise': 'allenarsi', 'act_recreation': 'divertirsi', 'act_animals': 'prendersi cura degli animali',
    'aut_eating': 'Mangiare', 'aut_sleeping': 'Dormire', 'aut_showering': 'Doccia', 'aut_cooking': 'Cucinare', 'aut_working': 'Lavoro', 'aut_homework': 'Compiti',
    'main_prompt': 'Cosa vuoi fare?', 'main_schedules': 'Orari ({})', 'main_create': 'Crea un orario',
    'main_status': 'Cosa stanno facendo i Sim', 'main_pause': 'Metti in pausa tutto', 'main_resume': 'Riprendi',
    'main_options': 'Opzioni', 'list_prompt': 'Scegli un orario.', 'create_prompt': 'Nome del nuovo orario.',
    'no_schedules': 'Ancora nessun orario. Scegli "Crea un orario".',
    'sched_activities': 'Attività ({})', 'sched_members': 'Membri ({})', 'sched_autonomy': 'Autonomia',
    'sched_rename': 'Rinomina', 'sched_turn_off': 'Disattiva', 'sched_turn_on': 'Attiva', 'sched_delete': 'Elimina orario',
    'block_add': '+ Aggiungi attività', 'options_title': 'Opzioni', 'options_language': 'Lingua: {}',
    'language_title': 'Quale lingua?', 'language_auto': 'Come il gioco',
    'notif_title': 'Sim Schedules', 'notif_start': 'Secondo "{}", è ora di {}!', 'pie_label': 'Sim Schedules...',
}
PL = {
    'title': 'Sim Schedules', 'ok': 'OK', 'back': 'Wstecz', 'cancel': 'Anuluj', 'add': 'Dodaj', 'remove': 'Usuń',
    'keep': 'Zostaw', 'delete': 'Usuń', 'move': 'Przenieś', 'yes': 'Tak', 'no': 'Nie',
    'task_sleep': 'Sen', 'task_eat': 'Jedzenie', 'task_shower': 'Prysznic', 'task_work': 'Praca', 'task_homework': 'Zadanie',
    'act_sleep': 'iść spać', 'act_eat': 'zjeść', 'act_shower': 'wziąć prysznic', 'act_work': 'popracować', 'act_homework': 'odrobić zadanie',
    'act_cooking': 'coś ugotować', 'act_exercise': 'poćwiczyć', 'act_recreation': 'się rozerwać', 'act_animals': 'zająć się zwierzętami',
    'aut_eating': 'Jedzenie', 'aut_sleeping': 'Sen', 'aut_showering': 'Prysznic', 'aut_cooking': 'Gotowanie', 'aut_working': 'Praca', 'aut_homework': 'Zadanie',
    'main_prompt': 'Co chcesz zrobić?', 'main_schedules': 'Harmonogramy ({})', 'main_create': 'Utwórz harmonogram',
    'main_status': 'Co robią Simowie', 'main_pause': 'Wstrzymaj wszystkie', 'main_resume': 'Wznów',
    'main_options': 'Opcje', 'list_prompt': 'Wybierz harmonogram.', 'create_prompt': 'Nazwa nowego harmonogramu.',
    'no_schedules': 'Brak harmonogramów. Wybierz „Utwórz harmonogram”.',
    'sched_activities': 'Aktywności ({})', 'sched_members': 'Członkowie ({})', 'sched_autonomy': 'Autonomia',
    'sched_rename': 'Zmień nazwę', 'sched_turn_off': 'Wyłącz', 'sched_turn_on': 'Włącz', 'sched_delete': 'Usuń harmonogram',
    'block_add': '+ Dodaj aktywność', 'options_title': 'Opcje', 'options_language': 'Język: {}',
    'language_title': 'Jaki język?', 'language_auto': 'Jak w grze',
    'notif_title': 'Sim Schedules', 'notif_start': 'Według „{}” czas {}!', 'pie_label': 'Sim Schedules...',
}

TABLES = {
    'en': EN, 'zh_cn': ZH_CN, 'zh_tw': ZH_TW, 'ja': JA, 'ko': KO,
    'fr': FR, 'de': DE, 'es': ES, 'pt_br': PT, 'ru': RU, 'it': IT, 'pl': PL,
}
_current = 'en'


def normalize(value):
    c = str(value or '').strip().lower().replace('-', '_')
    if c in TABLES:
        return c
    if c in ('zh', 'zh_cn', 'chs', 'cn', 'simplified chinese'):
        return 'zh_cn'
    if c in ('zh_tw', 'cht', 'tw', 'traditional chinese'):
        return 'zh_tw'
    if c in ('ja_jp', 'jp', 'japanese'):
        return 'ja'
    if c in ('ko_kr', 'kr', 'korean'):
        return 'ko'
    if c in ('pt', 'pt_br', 'pt_pt', 'portuguese', 'brazilian'):
        return 'pt_br'
    if c in ('fr_fr', 'french'):
        return 'fr'
    if c in ('de_de', 'german'):
        return 'de'
    if c in ('es_es', 'es_mx', 'spanish'):
        return 'es'
    if c in ('ru_ru', 'russian'):
        return 'ru'
    if c in ('it_it', 'italian'):
        return 'it'
    if c in ('pl_pl', 'polish'):
        return 'pl'
    if c.startswith('zh'):
        return 'zh_cn'
    if len(c) >= 2 and c[:2] in TABLES:
        return c[:2]
    return None


def detect_game_language():
    try:
        import sims4.localization as loc
        for attr in ('get_current_language', 'get_language', 'current_language'):
            if hasattr(loc, attr):
                v = getattr(loc, attr)
                v = v() if callable(v) else v
                code = normalize(v) or normalize(getattr(v, 'name', ''))
                if code:
                    return code
    except Exception:
        pass
    try:
        import services
        for name in ('localization_service', 'locale_service'):
            try:
                svc = services.get_service(name)
            except Exception:
                svc = None
            if svc is not None:
                for attr in ('current_language', 'language', 'get_current_language'):
                    v = getattr(svc, attr, None)
                    if v is None:
                        continue
                    if callable(v):
                        v = v()
                    code = normalize(v) or normalize(getattr(v, 'name', ''))
                    if code:
                        return code
    except Exception:
        pass
    return None


def set_language(setting):
    global _current
    if setting and str(setting) != 'auto':
        code = normalize(setting)
        _current = code or 'en'
        return _current
    code = detect_game_language()
    _current = code or 'en'
    return _current


def current():
    return _current


def language_name(code):
    for c, name in LANGUAGES:
        if c == code:
            return name
    return code


def L(key, *args, **kwargs):
    table = TABLES.get(_current) or {}
    s = table.get(key)
    if s is None:
        s = EN.get(key, key)
    if kwargs:
        try:
            return s.format(**kwargs)
        except Exception:
            return s
    if args:
        try:
            return s.format(*args)
        except Exception:
            return s
    return s
