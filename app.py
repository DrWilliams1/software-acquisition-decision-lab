"""Local, stateless build-versus-buy scenario workbench."""
from pathlib import Path
from decimal import Decimal
import csv
import io
import json
import re

from flask import Flask, Response, jsonify, render_template, request
from werkzeug.exceptions import SecurityError
from core import VERSION, ValidationError, calculate, default_scenario, load_data, sensitivity, validate_scenario

ROOT = Path(__file__).resolve().parent
FIELDS = [
    ('Scope', [
        ('name','Scenario name','text','An editable planning case, not a completed project.'),
        ('years','Planning horizon','years','Full years, from 1 to 10.'),
        ('users','Software users','people','Subscription availability respects published team limits.'),
        ('appointments_per_month','Monthly billable appointment units','units','Zoho billing usage, not necessarily jobs: multi-day appointments can consume multiple units.'),
        ('billing','Subscription commitment','select','Annual prices require an annual commitment; monthly prices are multiplied by 12.')]),
    ('Build: initial implementation', [
        ('analyst_hours','Systems analysis','hours','One-time effort at the BLS analyst median.'),
        ('developer_hours','Software development','hours','One-time effort at the BLS developer median.'),
        ('tester_hours','Quality assurance','hours','One-time effort at the BLS tester median.'),
        ('support_hours','Deployment and training','hours','One-time effort at the BLS support median.'),
        ('build_tools_upfront','Tools and environments','USD','One-time cost assumption.'),
        ('build_migration_upfront','Migration and integration','USD','One-time build cost assumption.')]),
    ('Build: ongoing operation', [
        ('build_annual_hosting','Annual hosting','USD / year','Starts in year 1; grows at the other-cost rate.'),
        ('build_annual_maintenance_hours','Annual maintenance effort','hours / year','Developer labor, starting in year 1.'),
        ('build_annual_support_hours','Annual support effort','hours / year','Support labor, starting in year 1.')]),
    ('Buy: adoption and ongoing operation', [
        ('buy_setup_hours','Initial setup effort','hours','One-time analyst labor.'),
        ('buy_training_hours','Initial training effort','hours','One-time support labor.'),
        ('buy_migration_upfront','Initial migration cost','USD','One-time cash cost.'),
        ('buy_annual_admin_hours','Annual administration','hours / year','Support labor, starting in year 1.'),
        ('buy_annual_integration_cost','Annual integration cost','USD / year','Starts in year 1; grows at the other-cost rate.')]),
    ('Cost adjustments', [
        ('overhead_pct','Labor overhead','%','Added to all modeled labor; wages alone exclude employer benefits and overhead.'),
        ('contingency_pct','Build contingency','%','Applied once to the complete build upfront subtotal.'),
        ('labor_growth_pct','Annual labor growth','%','Assumption applied to recurring labor from year 2.'),
        ('subscription_growth_pct','Annual subscription growth','%','Assumption applied from year 2; not a vendor forecast.'),
        ('other_growth_pct','Other annual cost growth','%','Assumption applied to hosting and recurring integration from year 2.')]),
]


def _chart(series, labels, width=840, height=230):
    """Build simple SVG coordinates; exact values are also supplied in tables."""
    maximum = max([Decimal(v) for s in series for v in s['values'] if v is not None] or [Decimal(0)])
    scale = maximum if maximum > 0 else Decimal(1)
    result=[]
    for s in series:
        points=[]
        markers=[]
        for i,v in enumerate(s['values']):
            if v is not None:
                x=72 + (width-108)*i/max(1,len(labels)-1)
                y=height-40-float(Decimal(v)/scale)*(height-70)
                points.append(f'{x:.2f},{y:.2f}')
                markers.append({'x':round(x,2),'y':round(y,2)})
        result.append({**s,'points':' '.join(points),'markers':markers})
    ticks=[{'x':72+(width-108)*i/max(1,len(labels)-1),'label':label} for i,label in enumerate(labels)]
    return {'series':result,'ticks':ticks,'maximum':str(maximum),'width':width,'height':height}


def create_app(config=None):
    app=Flask(__name__)
    app.config.from_mapping(DATA_DIR=ROOT/'data',DATA=None,SCENARIO=None,
                            MAX_CONTENT_LENGTH=32*1024,
                            TRUSTED_HOSTS=['localhost','127.0.0.1','[::1]'])
    if config:
        app.config.update(config)
    data=app.config['DATA'] if app.config['DATA'] is not None else load_data(app.config['DATA_DIR'])
    defaults=app.config['SCENARIO'] if app.config['SCENARIO'] is not None else default_scenario()
    defaults=validate_scenario(defaults)
    app.extensions['decision_data']=data

    @app.template_filter('money')
    def money(value):
        return 'Unavailable' if value is None else f'${Decimal(str(value)):,.2f}'

    @app.context_processor
    def common():
        return {'field_groups':FIELDS,'model_version':VERSION,'data':data}

    @app.after_request
    def headers(response):
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'"
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='same-origin'
        response.headers['Cache-Control']='no-store'
        return response

    def submitted():
        if request.args:
            raise ValidationError('Scenario inputs belong in the form, not the URL.')
        if request.mimetype != 'application/x-www-form-urlencoded':
            raise ValidationError('Use the scenario form to submit inputs.')
        for key in request.form:
            if len(request.form.getlist(key)) != 1:
                raise ValidationError(f'Provide one value for {key}.')
        return validate_scenario(request.form.to_dict())

    def evaluate(scenario):
        report=calculate(scenario,data)
        report['sensitivity']=sensitivity(scenario,data)
        return report

    def workbench(scenario):
        report=evaluate(scenario)
        colors=['purple','teal','amber','slate']
        available=[o for o in report['options'] if o['available']]
        cumulative=_chart([{'label':o['label'],'color':colors[i%len(colors)],
                            'values':[r['cumulative'] for r in o['annual_rows']]} for i,o in enumerate(available)],
                          [f'Year {i}' for i in range(1,report['years']+1)])
        sens=report['sensitivity']
        sens_series=[]
        for i,o in enumerate(report['options']):
            values=[]
            for point in sens['points']:
                found=next((v for v in point['options'] if v['id']==o['id']),None)
                values.append(found['total_cost'] if found and found['available'] else None)
            if any(v is not None for v in values):
                sens_series.append({'label':o['label'],'color':colors[i%len(colors)],'values':values})
        sensitivity_chart=_chart(sens_series,[p['multiplier']+'×' for p in sens['points']])
        return render_template('workbench.html',view='workbench',scenario=scenario,report=report,
                               cumulative=cumulative,sensitivity_chart=sensitivity_chart)

    @app.get('/')
    def home():
        if request.args:
            raise ValidationError('Use the scenario form to change the assumptions.')
        return workbench(defaults)

    @app.post('/calculate')
    def calculate_view():
        return workbench(submitted())

    @app.post('/export.json')
    def export_json():
        report=evaluate(submitted())
        return Response(json.dumps(report,ensure_ascii=False,indent=2)+'\n',mimetype='application/json',
                        headers={'Content-Disposition':'attachment; filename=software_acquisition_scenario.json'})

    @app.post('/export.csv')
    def export_csv():
        report=evaluate(submitted())
        fields=['scenario','option','available','reason','year','upfront','labor','hosting_or_integration','subscription','total','cumulative']
        out=io.StringIO(newline='');writer=csv.DictWriter(out,fieldnames=fields);writer.writeheader()
        for option in report['options']:
            for row in option['annual_rows'] or [{}]:
                record={'scenario':report['scenario']['name'],'option':option['label'],
                        'available':option['available'],'reason':option.get('reason') or '',**row}
                for key,value in record.items():
                    if isinstance(value,str) and (value[:1] in ('\t','\r','\n') or value.lstrip().startswith(('=','+','-','@'))):
                        record[key]="'"+value
                writer.writerow(record)
        return Response(out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=software_acquisition_annual_costs.csv'})

    @app.get('/benchmarks')
    def benchmarks():
        if set(request.args)-{'q','page'} or any(len(request.args.getlist(k))!=1 for k in request.args):
            raise ValidationError('Use one search term and one page number.')
        q=request.args.get('q','').strip();page_text=request.args.get('page','1')
        if len(q)>100 or not re.fullmatch(r'[0-9]{1,5}',page_text) or int(page_text)<1:
            raise ValidationError('Search is limited to 100 characters; page must be a positive integer.')
        rows=[r for r in data['wages'] if q.casefold() in (r['occupation_code']+' '+r['occupation_title']).casefold()]
        pages=max(1,(len(rows)+49)//50);page=min(int(page_text),pages)
        return render_template('benchmarks.html',view='benchmarks',rows=rows[(page-1)*50:page*50],total=len(rows),q=q,page=page,pages=pages)

    @app.get('/sources')
    def sources():
        return render_template('sources.html',view='sources')

    @app.get('/method')
    def method():
        return render_template('method.html',view='method')

    @app.errorhandler(ValidationError)
    def invalid(error):
        if request.path=='/export.json':
            return jsonify({'error':str(error)}),400
        return render_template('error.html',message=str(error)),400

    @app.errorhandler(SecurityError)
    def host_error(error):
        return Response('Use http://127.0.0.1:5000 locally.',status=400,mimetype='text/plain')

    @app.errorhandler(404)
    def not_found(error):
        return render_template('error.html',message='That page is not part of this decision lab.'),404

    @app.errorhandler(413)
    def too_large(error):
        return render_template('error.html',message='The submitted scenario exceeds the 32 KiB limit.'),413

    return app


if __name__=='__main__':
    create_app().run(host='127.0.0.1',port=5000,debug=False)
