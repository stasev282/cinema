from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
import matplotlib.pyplot as plt
import pandas as pd
from sqlalchemy import create_engine


def print_mom(mom):
    if mom >= 1:
        return f'МoМ %: 📈✅ {mom:.2%}'
    else:
        return f'МoМ %: 📈🔻 {mom:.2%}'


def create_simple_plot(name, x, y, file):
    plt.figure(figsize=(20, 8))

    plt.plot(x, y, color='blue', marker='o', label=name)

    plt.title(name)
    plt.xlabel(x.name)
    plt.ylabel(y.name)
    plt.legend()
    plt.grid()
    plt.savefig(file)
    plt.close()


def create_combo_plot(name, x1, y1, x2, y2, file):
    fig, ax = plt.subplots(figsize=(20, 8))
    
    ax.plot(x1, y1, color='green', marker='o', label=y1.name)
    
    ax1 = ax.twinx()
    ax1.bar(x2, y2, alpha=0.3)

    plt.title(name)
    ax.set_xlabel(x1.name)
    ax.set_ylabel(y1.name)
    ax1.set_ylabel(y2.name)
    ax.legend()
    plt.grid()
    plt.savefig(file)
    plt.close()


def calculate_metrics(pg_user: str, pg_password: str, pg_host: str, today: str) -> str:

    # Загрузка данных
    engine = create_engine(pg_host.format(pg_user, pg_password))

    users = pd.read_sql_query('select user_id, created_at from python_for_da.central_cinema_users',con=engine)
    user_payments = pd.read_sql_query('select partner_id, user_id, is_trial, payment_date from python_for_da.central_cinema_user_payments',con=engine)
    partner_commission = pd.read_sql_query('select partner_id, commission from python_for_da.central_cinema_partner_commission',con=engine)
    user_activity = pd.read_sql_query('select user_id, title_id, play_start, play_end from python_for_da.central_cinema_user_activity',con=engine)
    title = pd.read_sql_query('select title_id, duration from python_for_da.central_cinema_title',con=engine)

    # Подготовка данных
    user_payments['payment_date'] = user_payments['payment_date'].dt.to_period('d').dt.to_timestamp()
    user_activity['date'] = user_activity['play_start'].dt.to_period('d').dt.to_timestamp()

    yesterday = pd.to_datetime(datetime.strptime(today, '%Y-%m-%d') - timedelta(days=1))
    yesterday_prev_m = pd.to_datetime(yesterday - relativedelta(months=1))
    yesterday_prev_2_m = pd.to_datetime(yesterday - relativedelta(months=2))

    # Количество триалов
    trial_yesterday = len(user_payments[(user_payments['is_trial'] == 1) &
                                        (user_payments['payment_date'] == yesterday)])
    trial_yesterday_last_month = len(user_payments[(user_payments['is_trial'] == 1) &
                                                   (user_payments['payment_date'] == yesterday_prev_m)])
    mom_trial = trial_yesterday / trial_yesterday_last_month

    # Количество оплат
    payment_yesterday = len(user_payments[(user_payments['is_trial'] == 0) &
                                          (user_payments['payment_date'] == yesterday)])
    payment_yesterday_last_month = len(user_payments[(user_payments['is_trial'] == 0) &
                                                     (user_payments['payment_date'] == yesterday_prev_m)])
    mom_payment = payment_yesterday / payment_yesterday_last_month

    # Конверсия в первую оплату
    trials = user_payments[user_payments['is_trial'] == 1].copy()
    pays = user_payments[user_payments['is_trial'] == 0].copy()

    first_trial = (trials.groupby('user_id')['payment_date']
                         .min()
                         .dt.floor('D')
                         .rename('trial_day'))

    first_pay = (pays.groupby('user_id')['payment_date']
                     .min()
                     .dt.floor('D')
                     .rename('pay_day'))

    df_fp = first_trial.to_frame().join(first_pay, how='left')

    daily_first_trials = df_fp.groupby('trial_day').size()

    daily_first_pays = df_fp.groupby('pay_day').size()


    conv = daily_first_pays[yesterday] / daily_first_trials[yesterday_prev_m]
    conv_last_month = daily_first_pays[yesterday_prev_m] / daily_first_trials[yesterday_prev_2_m]
    mom_conv = conv / conv_last_month

    # Валовый Cash-In
    ARPU = 299
    cash_yesterday = user_payments[(user_payments['is_trial'] == 0) &
                                   (user_payments['payment_date'] == yesterday)]['user_id'].count() * ARPU
    cash_yesterday_last_month = user_payments[(user_payments['is_trial'] == 0) &
                                              (user_payments['payment_date'] == yesterday_prev_m)]['user_id'].count() * ARPU
    mom_cash = cash_yesterday / cash_yesterday_last_month

    # CAC
    df_comission_merged = user_payments.merge(partner_commission, how='inner', on='partner_id')

    CAC_avg_yesterday = df_comission_merged[(df_comission_merged['is_trial'] == 1) &
                                            (df_comission_merged['payment_date'] == yesterday)]['commission'].mean()
    CAC_avg_yesterday_last_month = df_comission_merged[(df_comission_merged['is_trial'] == 1) &
                                                       (df_comission_merged['payment_date'] == yesterday_prev_m)]['commission'].mean()
    mom_CAC_avg = CAC_avg_yesterday / CAC_avg_yesterday_last_month

    # Прогнозируемый LTR
    # Когорты
    users['cohort'] = users['created_at'].dt.to_period('M').dt.to_timestamp().dt.strftime('%Y-%m-%d')

    df_coh_agg = (users.groupby('cohort')
                       .agg(cnt_user = ('user_id','count'))
                       .reset_index()
                       .sort_values('cohort'))

    # Оплаты
    user_payments['payment_month'] = user_payments['payment_date'].dt.to_period('M').dt.to_timestamp().dt.strftime('%Y-%m-%d')

    merged_users = pd.merge(users, user_payments, on='user_id', how='inner')


    # Сводная абсолютный ретеншен
    df_pivot_cohorts = pd.pivot_table(data=merged_users,
                                      index='cohort', 
                                      columns='payment_month',
                                      values='user_id',
                                      aggfunc='nunique',
                                      fill_value=0)

    # Относительный ретеншен
    df_retention = pd.merge(df_pivot_cohorts.reset_index(),df_coh_agg, on='cohort', how='inner')

    for cohort in df_retention['cohort']:
        column_name = f'{cohort[:7]}_ret'
        df_retention[column_name] = df_retention[cohort] / df_retention['cnt_user']

    ret_cols = [col for col in df_retention.columns if col.endswith('_ret')]

    # LT
    df_retention['LT'] = df_retention[ret_cols].sum(axis=1).round(3)

    df_retention['cohort_date'] = pd.to_datetime(df_retention['cohort'])

    # Периоды текущие
    df_mature_yesterday = df_retention[df_retention['cohort_date'] <= yesterday]
    mean_LT_yesterday = df_mature_yesterday['LT'].mean()


    # Периоды до прошлого месяца
    df_mature_prev = df_retention[df_retention['cohort_date'] <= yesterday_prev_m]
    mean_LT_prev_month = df_mature_prev['LT'].mean()

        
    LTR_yesterday = mean_LT_yesterday * ARPU
    LTR_yesterday_last_month = mean_LT_prev_month * ARPU

    mom_LTR = LTR_yesterday / LTR_yesterday_last_month

    # Прогнозируемый LTV
    LTV_yesterday = LTR_yesterday - CAC_avg_yesterday
    LTV_yesterday_last_month = LTR_yesterday_last_month - CAC_avg_yesterday_last_month
    mom_LTV = LTV_yesterday / LTV_yesterday_last_month

    # Среднее время сессии
    user_activity['session'] = (user_activity['play_end'] - user_activity['play_start']).dt.total_seconds() / 60

    duration_yesterday = user_activity[user_activity['date'] == yesterday]['session'].mean()
    duration_yesterday_last_month = user_activity[user_activity['date'] == yesterday_prev_m]['session'].mean()
    mom_duration = duration_yesterday / duration_yesterday_last_month

    # Досматриваемость
    df_user_title = user_activity.merge(title, how='inner', on='title_id')
    df_user_title['time'] = df_user_title['session'] / df_user_title['duration']

    completion_yesterday = df_user_title[df_user_title['date'] == yesterday]['time'].mean()
    completion_yesterday_last_month = df_user_title[df_user_title['date'] == yesterday_prev_m]['time'].mean()
    mom_completion = completion_yesterday / completion_yesterday_last_month

    # Уникальное количество смотревших
    nusers_yesterday = df_user_title[(df_user_title['date'] == yesterday)]['user_id'].nunique()
    nusers_yesterday_last_month = df_user_title[(df_user_title['date'] == yesterday_prev_m)]['user_id'].nunique()
    mom_nusers = nusers_yesterday / nusers_yesterday_last_month
    
    # Daily Active Subscribers (активные платящие зрители)

    payers_yesterday = set(
    user_payments[
        (user_payments['is_trial'] == 0) &
        (user_payments['payment_date'] <= yesterday)
    ]['user_id'].unique()
    )

    viewers_yesterday = set(
    user_activity[user_activity['date'] == yesterday]['user_id'].unique()
    )

    das_yesterday = len(payers_yesterday & viewers_yesterday)

    payers_yesterday_last_month = set(
    user_payments[
        (user_payments['is_trial'] == 0) &
        (user_payments['payment_date'] <= yesterday_prev_m)
    ]['user_id'].unique()
    )

    viewers_yesterday_last_month = set(
    user_activity[user_activity['date'] == yesterday_prev_m]['user_id'].unique()
    )

    das_yesterday_last_month = len(payers_yesterday_last_month & viewers_yesterday_last_month)

    mom_das = das_yesterday / das_yesterday_last_month
    
    # Среднее время просмотра на пользователя (минуты на активного юзера)

    df_day_yesterday = user_activity[user_activity['date'] == yesterday]
    total_watch_yesterday = df_day_yesterday['session'].sum()
    active_users_yesterday = df_day_yesterday['user_id'].nunique()
    avg_watch_per_user_yesterday = (
        total_watch_yesterday / active_users_yesterday
        if active_users_yesterday > 0 else 0
    )

    df_day_prev_m = user_activity[user_activity['date'] == yesterday_prev_m]
    total_watch_prev_m = df_day_prev_m['session'].sum()
    active_users_prev_m = df_day_prev_m['user_id'].nunique()
    avg_watch_per_user_prev_m = (
        total_watch_prev_m / active_users_prev_m
        if active_users_prev_m > 0 else 0
    )

    mom_avg_watch_per_user = (
        avg_watch_per_user_yesterday / avg_watch_per_user_prev_m
        if avg_watch_per_user_prev_m > 0 else 1
    )


    message = f'''
    Central Cinema 🍿
    
    на
    
    вчера (в прошлом месяце)
    
    🔷Количество триалов
    
    {trial_yesterday} ({trial_yesterday_last_month})
    
    {print_mom(mom_trial)}
    
    🔷Количество оплат
    
    {payment_yesterday} ({payment_yesterday_last_month})
    
    {print_mom(mom_payment)}
    
    🔷Конверсия в первую оплату (%)
    
    {conv:.2%} ({conv_last_month:.2%})
    
    {print_mom(mom_conv)}
    
    💰Валовый Cash-In
    
    {cash_yesterday} ({cash_yesterday_last_month})
    
    {print_mom(mom_cash)}
    
    💰CAC
    
    {CAC_avg_yesterday:.2f} ({CAC_avg_yesterday_last_month:.2f})
    
    {print_mom(mom_CAC_avg)}
    
    💰Прогнозируемый LTR
    
    {LTR_yesterday:.2f} ({LTR_yesterday_last_month:.2f})
    
    {print_mom(mom_LTR)}
    
    💰Прогнозируемый LTV
    
    {LTV_yesterday:.2f} ({LTV_yesterday_last_month:.2f})
    
    {print_mom(mom_LTV)}
    
    ⏱️Среднее время сессии (мин.)
    
    {duration_yesterday:.2f} ({duration_yesterday_last_month:.2f})
    
    {print_mom(mom_duration)}
    
    ⏱️Досматриваемость
    
    {completion_yesterday:.4f} ({completion_yesterday_last_month:.4f})
    
    {print_mom(mom_completion)}
    
    ⏱️Уникальные зрители
    
    {nusers_yesterday} ({nusers_yesterday_last_month})
    
    {print_mom(mom_nusers)}

    👥Активные платящие зрители

    {das_yesterday} ({das_yesterday_last_month})

    {print_mom(mom_das)}

    ⏱️Среднее время просмотра на пользователя (мин.)
        
    {avg_watch_per_user_yesterday:.2f} ({avg_watch_per_user_prev_m:.2f})
        
    {print_mom(mom_avg_watch_per_user)}
    '''

    return message


def month_metrics(pg_user: str, pg_password: str, pg_host: str, today: str) -> list:

     # Загрузка данных
    engine = create_engine(pg_host.format(pg_user, pg_password))

    users = pd.read_sql_query('select user_id, created_at from python_for_da.central_cinema_users',con=engine)
    user_payments = pd.read_sql_query('select partner_id, user_id, user_payment_id, is_trial, payment_date from python_for_da.central_cinema_user_payments',con=engine)
    user_activity = pd.read_sql_query('select user_id, title_id, play_start, play_end from python_for_da.central_cinema_user_activity',con=engine)
    title = pd.read_sql_query('select title_id, duration from python_for_da.central_cinema_title',con=engine)


    # Подготовка данных
    users['created_at'] = users['created_at'].dt.to_period('d').dt.to_timestamp()
    user_payments['payment_date'] = user_payments['payment_date'].dt.to_period('d').dt.to_timestamp()
    user_activity['day_start'] = user_activity['play_start'].dt.to_period('d').dt.to_timestamp()

    today_m = datetime.strptime(today, '%Y-%m-%d').strftime('%m')
    prev_m = int(today_m) - 1
    prev2m = prev_m - 1
    year = 2025

    # Количество оплат
    df_not_trial = (user_payments[(user_payments['is_trial'] == 0) &
                                  (user_payments['payment_date'].dt.month == prev_m) &
                                  (user_payments['payment_date'].dt.year == year)]
                   .groupby('payment_date')
                   .agg(cnt=('user_payment_id', 'count'))
                   .reset_index())

    # Конверсия в первую оплату

    # 1. Оплаты с признаком is_trial = 1 за месяц, предшествующий предыдущему
    df_prev2m = user_payments[(user_payments['is_trial'] == 1) &
                              (user_payments['payment_date'].dt.month == prev2m) &
                              (user_payments['payment_date'].dt.year == year)]

    # 2. Оплаты с признаком is_trial = 0 за предыдущий месяц по пользователям, которые попали в пункт 1
    df_prev_not_trial = user_payments[(user_payments['is_trial'] == 0) &
                                      (user_payments['payment_date'].dt.month == prev_m) &
                                      (user_payments['payment_date'].dt.year == year) &
                                      (user_payments['user_id'].isin(df_prev2m['user_id']))]

    # 3. Сгруппируй пункт 1 по дням
    df_prev2m = df_prev2m.copy()
    df_prev2m['day'] = df_prev2m['payment_date'].dt.day
    df_prev2m = df_prev2m.groupby(['day', 'payment_date']).agg(trial=('user_payment_id', 'count')).reset_index()

    # 4. Сгруппируй пункт 2 по дням
    df_prev_not_trial = df_prev_not_trial.copy()
    df_prev_not_trial['day'] = df_prev_not_trial['payment_date'].dt.day
    df_prev_not_trial = df_prev_not_trial.groupby(['day', 'payment_date']).agg(payment=('user_payment_id', 'count')).reset_index()
    
    # 5. Соедини полученные датасеты пункта 3 и 4 по дню месяца
    df_merged = df_prev2m.merge(df_prev_not_trial, how='inner', on='day')
    df_merged['conv'] = df_merged['payment'] / df_merged['trial']
    df_merged = df_merged.drop('payment_date_x', axis=1)

    # Валовый cash-in
    ARPU = 299
    df_not_trial['cash_in'] = df_not_trial['cnt'] * ARPU

    # Среднее время сессии
    user_activity['session'] = (user_activity['play_end'] - user_activity['play_start']).dt.total_seconds() / 60
    avg_session = (user_activity[(user_activity['play_start'].dt.month == prev_m) &
                                 (user_activity['play_start'].dt.year == year)]
                  .groupby('day_start')
                  .agg(session=('session', 'mean'))
                  .reset_index())

    # Досматриваемость
    screen_time = user_activity.merge(title, how='inner', on='title_id')
    screen_time['time'] = screen_time['session'] / screen_time['duration']

    screen_time = (screen_time[(screen_time['day_start'].dt.month == prev_m) &
                               (screen_time['day_start'].dt.year == year)]
                  .groupby('day_start')
                  .agg(avg_time=('time', 'mean'))
                  .reset_index())

    # Уникальное количество смотревших
    unique_users = (user_activity[(user_activity['day_start'].dt.month == prev_m) &
                                  (user_activity['day_start'].dt.year == year)]
                   .groupby('day_start')
                   .agg(cnt_users=('user_id', 'nunique'))
                   .reset_index())

    # Строим графики
    files = ['count_trial.png', 'cash_in.png', 'unique_users.png', 'conversion.png', 'screen_time.png', 'users_activity.png']
    create_simple_plot('Количество триалов',
                       df_merged['day'],
                       df_merged['trial'],
                       files[0])
    create_simple_plot('Cash-in',
                       df_not_trial['payment_date'],
                       df_not_trial['cash_in'],
                       files[1])
    create_simple_plot('Уникальные посетители',
                       unique_users['day_start'],
                       unique_users['cnt_users'],
                       files[2])
    create_combo_plot('Количество оплат + конверсия',
                      df_not_trial['payment_date'],
                      df_not_trial['cnt'],
                      df_merged['payment_date_y'],
                      df_merged['conv'],
                      files[3])
    create_combo_plot('Среднее время сессии + досматриваемость',
                      avg_session['day_start'],
                      avg_session['session'],
                      screen_time['day_start'],
                      screen_time['avg_time'],
                      files[4])


    user_activity['hour'] = user_activity['play_start'].dt.hour
    user_activity['week_day'] = user_activity['play_start'].dt.weekday

    weekdays = (user_activity[user_activity['week_day']
               .isin([0, 1, 2, 3, 4])]
               .groupby('hour')
               .agg(activity=('user_id', 'count'))
               .reset_index())

    weekends = (user_activity[user_activity['week_day']
               .isin([5, 6])]
               .groupby('hour')
               .agg(activity=('user_id', 'count'))
               .reset_index())

    plt.figure(figsize=(15, 5))

    plt.plot(weekdays['hour'], weekdays['activity'], color='blue', marker='o', label='Будние дни')
    plt.plot(weekends['hour'], weekends['activity'], color='green', marker='v', label='Выходные дни')

    plt.title('Метрики: активность пользователей по часам в разные дни недели')
    plt.xlabel('Часы')
    plt.ylabel('Активность пользователей')
    plt.legend()
    plt.grid()
    plt.savefig(files[5])
    plt.close()

    return files